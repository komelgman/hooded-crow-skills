"""Find structured context records or matching lines in local Markdown."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys

from context_markup import CALLOUT, FENCE, QUOTE, agent_regions
from context_support import documents, result_envelope
from document_metadata import CONTEXT_FIELDS, document_properties, document_role, frontmatter_end


OPERATION = "task-context.find"
STATUSES = {
    "question": {"open", "deferred", "answered", "closed"},
    "fact": {"recorded", "disputed", "superseded"},
    "decision": {"accepted", "superseded", "revoked"},
    "proposal": {"proposed", "accepted", "rejected"},
    "risk": {"open", "mitigated", "accepted", "closed"},
    "history": {"archived"},
    "action": {"open", "in-progress", "done", "cancelled"},
}


def nonempty(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def reject_constant(value):
    raise ValueError(f"Not a JSON value: {value}")


def finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"JSON number cannot be represented as a finite value: {value}")
    return number


def load_record(text: str) -> dict:
    return json.loads(text, object_pairs_hook=unique_keys,
                      parse_constant=reject_constant, parse_float=finite_float)


def validate_record(record: dict) -> None:
    if not isinstance(record, dict) or type(record.get("schema_version")) is not int or record["schema_version"] != 1:
        raise ValueError("A context record must be an object with schema_version=1")
    for key in ("id", "type", "status", "summary"):
        if not nonempty(record.get(key)):
            raise ValueError(f"Missing nonempty {key}")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", record["id"]):
        raise ValueError("id must be a stable ASCII identifier (1..128 characters)")
    if "supersedes" in record and (
            not isinstance(record["supersedes"], str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", record["supersedes"])):
        raise ValueError("supersedes must be a stable record ID")
    for key in ("type", "status"):
        if not re.fullmatch(r"[a-z][a-z0-9-]*", record[key]):
            raise ValueError(f"{key} must be a lowercase identifier")
    if record["type"] in STATUSES and record["status"] not in STATUSES[record["type"]]:
        raise ValueError(f"Invalid status for {record['type']}: {record['status']}")
    if "\n" in record["summary"] or "\r" in record["summary"]:
        raise ValueError("summary must be one line; keep full context in the note body")
    targets = record.get("applies_to")
    if not isinstance(targets, list) or not targets or not all(nonempty(item) for item in targets):
        raise ValueError("applies_to must contain at least one document/section or task reference")
    sources = record.get("provenance")
    if not isinstance(sources, list) or not sources:
        raise ValueError("provenance must contain at least one actual source")
    for source in sources:
        if not isinstance(source, dict) or not all(nonempty(source.get(key)) for key in ("kind", "ref", "locator")):
            raise ValueError("Each provenance source needs kind, ref and locator")
        if not re.fullmatch(r"[a-z][a-z0-9-]*", source["kind"]):
            raise ValueError("provenance.kind must be a lowercase identifier")
        if "revision" not in source or (source["revision"] is not None and not nonempty(source["revision"])):
            raise ValueError("provenance.revision must be a known version or explicit null when unknown")
        if source["kind"] == "dialogue" and source.get("role") not in ("user", "assistant"):
            raise ValueError("Dialogue provenance must identify role=user or role=assistant")


def read_records(text: str, path: Path) -> tuple[list[dict], list[str]]:
    records, errors = [], []
    fence = None
    info, start, body = "", 0, []
    lines = text.lstrip("\ufeff").splitlines(keepends=True)
    try:
        prefix = frontmatter_end(lines)
        metadata = document_properties(text)
    except ValueError as error:
        return [], [f"{path}:1: {error}"]
    if any("context-" + field in metadata for field in CONTEXT_FIELDS):
        try:
            if metadata.get("document-role") != "context":
                raise ValueError("Document context properties require document-role: context")
            record = {field.replace("-", "_"): metadata["context-" + field]
                      for field in CONTEXT_FIELDS if "context-" + field in metadata}
            record["schema_version"] = 1
            # YAML also accepts dates, aliases and nonfinite numbers; the result is JSON.
            json.dumps(record, allow_nan=False)
            validate_record(record)
            records.append({**record, "document": str(path), "line": 1})
        except (TypeError, ValueError) as error:
            errors.append(f"{path}:1: {error}")
    for number, line in enumerate(lines, 1):
        if number <= prefix:
            continue
        candidate = FENCE.fullmatch(line.rstrip("\r\n"))
        if fence is not None:
            if candidate and candidate[1][0] == fence[0] and len(candidate[1]) >= fence[1] and not candidate[2].strip():
                if info == "task-context":
                    try:
                        record = load_record("".join(body))
                        validate_record(record)
                        records.append({**record, "document": str(path), "line": start})
                    except ValueError as error:
                        errors.append(f"{path}:{start}: {error}")
                fence = None
            elif info == "task-context":
                body.append(line)
            continue
        if candidate and (candidate[1][0] != "`" or "`" not in candidate[2]):
            fence = candidate[1][0], len(candidate[1])
            info, start, body = candidate[2].strip(), number, []
    if fence is not None and info == "task-context":
        errors.append(f"{path}:{start}: unclosed task-context record fence")
    return records, errors


def read_notices(text: str, path: Path) -> tuple[list[dict], list[str], list[dict]]:
    """Use the cleanup boundaries; literal examples and link-only notices keep their meaning."""
    records, errors, unindexed = [], [], []
    lines = text.lstrip("\ufeff").splitlines()
    try:
        regions = agent_regions(text)
    except ValueError as error:
        return [], [f"{path}: {error}"], []
    for region in regions:
        header = CALLOUT.fullmatch(lines[region.start])
        if not header or region.is_navigation:
            continue
        kind, title = header[1].lower()[6:], (header[2] or "").strip()
        payloads, fence = [], None
        for line in lines[region.start + 1:region.end]:
            quote = QUOTE.fullmatch(line)
            if not quote:
                continue
            if quote[1].startswith(("    ", "\t")):
                continue
            content = quote[1].strip()
            delimiter = FENCE.fullmatch(quote[1])
            if fence is not None:
                if delimiter and delimiter[1][0] == fence[0] and len(delimiter[1]) >= fence[1] and not delimiter[2].strip():
                    fence = None
                continue
            if delimiter and (delimiter[1][0] != "`" or "`" not in delimiter[2]):
                fence = delimiter[1][0], len(delimiter[1])
            elif content.startswith("<!-- task-context "):
                payloads.append(content[len("<!-- task-context "):-3].strip() if content.endswith("-->") else "")
        location = {"document": str(path), "line": region.start + 1}
        if not payloads:
            unindexed.append({"type": kind, "summary": title, **location})
            continue
        try:
            if len(payloads) != 1:
                raise ValueError("Use one task-context metadata comment per notice")
            record = load_record(payloads[0])
            if not isinstance(record, dict):
                raise ValueError("Notice metadata must be a JSON object")
            if "type" in record or "summary" in record:
                raise ValueError("Notice type and summary come from the callout header")
            record = {"schema_version": 1, **record, "type": kind, "summary": title}
            validate_record(record)
            records.append({**record, **location})
        except ValueError as error:
            errors.append(f"{path}:{region.start + 1}: {error}")
    return records, errors, unindexed


def matches_document(record: dict, document: Path) -> bool:
    for ref in record["applies_to"]:
        if "://" in ref or ref.startswith(("task:", "urn:")):
            continue
        target = ref.split("#", 1)[0]
        note = Path(record["document"])
        local = note.parent / target if target else note
        if local.resolve() == document:
            return True
    return False


def describe() -> dict:
    return {"schema_version": "1.0", "operation": OPERATION,
            "arguments": [{"name": name} for name in ("--input", "--type", "--status", "--open-questions",
                          "--source-kind", "--document", "--text", "--full-text", "--format")],
            "defaults": {"format": "text", "filters": "all structured records in selected files"},
            "side_effects": [], "exit_codes": {"success": 0, "incomplete_or_invalid": 1, "invalid_arguments": 2}}


def search_lines(paths: list[Path], phrase: str, options: dict) -> dict:
    """A Markdown line has no inferred record status, even near a valid notice."""
    matches, errors = [], []
    needle = re.compile(re.escape(phrase), re.IGNORECASE)
    for path in paths:
        try:
            lines = path.read_text(encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeError) as error:
            errors.append(f"{path}: {error}")
            continue
        for number, line in enumerate(lines, 1):
            match = needle.search(line)
            if not match:
                continue
            start = max(0, match.start() - 80) if len(line) > 240 else 0
            matches.append({"document": str(path), "line": number, "excerpt": line[start:start + 240]})
    result = {"matches": matches, "files_scanned": len(paths), "coverage": "markdown-lines"}
    return result_envelope(options, operation=OPERATION, result=result, errors=errors)


def main(argv=None) -> int:
    from context_support import configure_stdio
    configure_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, nargs="+", action="extend", help="Markdown files/directories; repeatable")
    parser.add_argument("--type", action="append", dest="types", help="Record type; repeatable")
    parser.add_argument("--status", action="append", help="Record status; repeatable")
    parser.add_argument("--open-questions", action="store_true", help="Unclosed questions: open, deferred or answered")
    parser.add_argument("--source-kind", action="append", help="Provenance kind, e.g. dialogue, code, wiki, tracker")
    parser.add_argument("--document", type=Path, help="Only records applying to this local document")
    parser.add_argument("--text", help="Case-insensitive substring of id or summary")
    parser.add_argument("--full-text", help="Find literal text in Markdown lines, without record filters")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--describe", action="store_true")
    args = parser.parse_args(argv)
    if args.describe:
        print(json.dumps(describe(), ensure_ascii=False))
        return 0
    if not args.input:
        parser.error("--input is required")
    if args.open_questions and (args.types or args.status):
        parser.error("--open-questions cannot be combined with --type or --status")
    if args.full_text is not None:
        if not args.full_text.strip() or args.full_text.splitlines() != [args.full_text]:
            parser.error("--full-text requires a nonempty single-line phrase")
        if (args.open_questions or args.types or args.status or args.source_kind or
                args.document or args.text is not None):
            parser.error("--full-text cannot be combined with record filters")
        options = {"input": [str(p) for p in args.input], "full_text": args.full_text}
        try:
            paths, _ = documents(args.input)
            envelope = search_lines(paths, args.full_text, options)
        except (OSError, ValueError) as error:
            envelope = result_envelope(options, operation=OPERATION, error=error)
        if args.format == "json":
            print(json.dumps(envelope, ensure_ascii=False))
        else:
            hits = envelope["result"].get("matches", [])
            for hit in hits:
                print(f"{hit['document']}:{hit['line']}: {hit['excerpt']}")
            print(f"Matching lines: {len(hits)}; coverage: Markdown source, no status inferred")
            for message in envelope["errors"]:
                print(f"CONTEXT_SEARCH_ERROR: {message}", file=sys.stderr)
        return 0 if envelope["complete"] else 1
    types = ["question"] if args.open_questions else args.types
    statuses = ["open", "deferred", "answered"] if args.open_questions else args.status
    options = {"input": [str(p) for p in args.input], "types": types, "statuses": statuses,
               "source_kinds": args.source_kind, "document": str(args.document) if args.document else None,
               "text": args.text}
    try:
        paths, _ = documents(args.input)
        records, errors, unindexed, unindexed_notices = [], [], [], []
        seen = {}
        for path in paths:
            try:
                text = path.read_bytes().decode("utf-8")
                role = document_role(text)
                items, problems = read_records(text, path)
                notices, notice_errors, candidates = read_notices(text, path)
                items.extend(notices)
                problems.extend(notice_errors)
                unindexed_notices.extend(candidates)
                items = [{**item, "document_role": role} for item in items]
            except (OSError, ValueError) as error:
                items, problems = [], [f"{path}: {error}"]
            if not items:
                unindexed.append(str(path))
            errors.extend(problems)
            for item in items:
                if item["id"] in seen:
                    errors.append(f"Duplicate record id {item['id']}: {seen[item['id']]} and {path}:{item['line']}")
                seen[item["id"]] = f"{path}:{item['line']}"
                records.append(item)
        selected = [r for r in records if
                    (not types or r["type"] in types) and (not statuses or r["status"] in statuses)
                    and (not args.source_kind or any(p["kind"] in args.source_kind for p in r["provenance"]))
                    and (not args.document or matches_document(r, args.document.resolve()))
                    and (not args.text or args.text.casefold() in (r["id"] + " " + r["summary"]).casefold())]
        # Full note bodies are deliberately absent from the discovery result.
        fields = ("id", "type", "status", "summary", "applies_to", "document", "line", "document_role", "supersedes")
        summaries = []
        for record in selected:
            summary = {k: record[k] for k in fields if k in record}
            summary["provenance"] = []
            for source in record["provenance"]:
                pointer = {k: source[k] for k in ("kind", "ref", "locator", "revision")}
                if source["kind"] == "dialogue":
                    pointer["role"] = source["role"]
                summary["provenance"].append(pointer)
            summaries.append(summary)
        result = {"records": summaries,
                  "files_scanned": len(paths), "records_scanned": len(records),
                  "coverage": "structured-records-only", "unindexed_files": unindexed,
                  "unindexed_notices": unindexed_notices}
        warnings = [f"{len(unindexed)} files have no valid structured records; prose is not classified"] if unindexed else []
        if unindexed_notices:
            warnings.append(f"{len(unindexed_notices)} notices have no record metadata; inspect their content or linked record before classifying status")
        envelope = result_envelope(options, operation=OPERATION, result=result, errors=errors, warnings=warnings)
    except (OSError, ValueError) as error:
        envelope = result_envelope(options, operation=OPERATION, error=error)
    if args.format == "json":
        print(json.dumps(envelope, ensure_ascii=False))
    else:
        for item in envelope["result"].get("records", []):
            print(f"{item['id']} [{item['type']}/{item['status']}] {item['summary']}")
            print(f"  Full context: {item['document']}:{item['line']}")
            for source in item["provenance"]:
                author = f" ({source['role']})" if source["kind"] == "dialogue" else ""
                print(f"  Source: {source['kind']}{author} {source['ref']} @ {source['revision'] or 'unknown revision'}; {source['locator']}")
        print(f"Records: {len(envelope['result'].get('records', []))}; coverage: structured records in selected files")
        for item in envelope["result"].get("unindexed_notices", []):
            print(f"Unindexed notice [{item['type']}/?] {item['summary']} @ {item['document']}:{item['line']}")
        for message in envelope["warnings"]:
            print(f"WARNING: {message}", file=sys.stderr)
        for message in envelope["errors"]:
            print(f"CONTEXT_INDEX_ERROR: {message}", file=sys.stderr)
    return 0 if envelope["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
