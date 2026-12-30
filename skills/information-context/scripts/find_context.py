"""Find structured context records or matching lines in local Markdown."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

from context_markup import headings
from context_records import (Inventory, matches_document, read_notices, read_records,
                             summary, validate_record)
from context_support import absolute, input_path, result_envelope, select_scope


# Keep the original parsing API for callers that import these helpers from this command.
__all__ = ["main", "read_notices", "read_records", "validate_record"]
OPERATION = "task-context.find"


def describe() -> dict:
    return {"schema_version": "1.0", "operation": OPERATION,
            "arguments": [{"name": name} for name in ("--input", "--type", "--status", "--open-questions",
                          "--source-kind", "--document", "--text", "--full-text", "--format", "--group", "--whole",
                          "--root", "--view-root", "--evidence", "--related", "--audit")],
            "defaults": {"format": "text", "filters": "all structured records in selected files"},
            "side_effects": [], "exit_codes": {"success": 0, "incomplete_or_invalid": 1, "invalid_arguments": 2}}


def search_lines(scope, phrase: str, options: dict) -> dict:
    """A Markdown line has no inferred record status, even near a valid notice."""
    matches, errors, groups = [], scope.coverage_errors(), {}
    expression = re.escape(phrase)
    if options["whole"]:
        boundary = r"\d" if phrase.isdecimal() else r"\w"
        expression = f"(?<!{boundary}){expression}(?!{boundary})"
    needle = re.compile(expression, re.IGNORECASE)
    for path in scope.paths:
        try:
            text = input_path(path).read_text(encoding="utf-8-sig")
            lines = text.splitlines()
        except (OSError, UnicodeError) as error:
            errors.append(f"{path}: {error}")
            continue
        try:
            sections = iter(headings(text) if options["group"] else [])
        except ValueError:
            sections = iter(())
        section, following = None, next(sections, None)
        for number, line in enumerate(lines, 1):
            if following and number >= following["line"]:
                section, following = following, next(sections, None)
            match = needle.search(line)
            if not match:
                continue
            start = max(0, match.start() - 80) if len(line) > 240 else 0
            matches.append({"document": str(path), "line": number, "excerpt": line[start:start + 240]})
            if options["group"]:
                heading_line = section["line"] if section else None
                group = groups.setdefault((path, heading_line), {
                    "document": str(path), "section": section["title"] if section else None,
                    "heading_line": heading_line, "lines": []})
                group["lines"].append(number)
    result = {"matches": matches, "files_scanned": len(scope.paths), "coverage": "markdown-lines",
              "skipped_links": scope.skipped_links, "roots": list(map(str, scope.inputs))}
    if options["group"]:
        result["groups"] = list(groups.values())
    return result_envelope(options, operation=OPERATION, result=result, errors=errors)


def main(argv=None) -> int:
    from context_support import configure_stdio
    configure_stdio()
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--input", type=Path, nargs="+", action="extend", help="Markdown files/directories; repeatable")
    parser.add_argument("--type", action="append", dest="types", help="Record type; repeatable")
    parser.add_argument("--status", action="append", help="Record status; repeatable")
    parser.add_argument("--open-questions", action="store_true", help="Unclosed questions: open, deferred or answered")
    parser.add_argument("--source-kind", action="append", help="Provenance kind, e.g. dialogue, code, wiki, tracker")
    parser.add_argument("--document", type=Path, help="Only records applying to this local document")
    parser.add_argument("--text", help="Case-insensitive substring of id or summary")
    parser.add_argument("--full-text", help="Find literal text in Markdown lines, without record filters")
    parser.add_argument("--root", type=Path, help="Local boundary for every input")
    parser.add_argument("--view-root", action="append", type=Path, help="Exclude a declared view or its directory")
    parser.add_argument("--evidence", action="append", type=Path, help="Local evidence path for --audit, no extra reads")
    parser.add_argument("--related", action="store_true", help="Also show incoming and outgoing replacements")
    parser.add_argument("--audit", action="store_true", help="Verify selected Markdown bindings and declared view roles")
    parser.add_argument("--group", action="store_true", help="Group full-text results by headings")
    parser.add_argument("--whole", action="store_true", help="Match whole numbers or words in full-text mode")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--describe", action="store_true")
    args = parser.parse_args(argv)
    if args.describe:
        print(json.dumps(describe(), ensure_ascii=False))
        return 0
    if not args.input:
        parser.error("--input is required")
    if args.evidence and not args.audit:
        parser.error("--evidence requires --audit")
    if args.open_questions and (args.types or args.status):
        parser.error("--open-questions cannot be combined with --type or --status")
    common = {"input": [str(p) for p in args.input], "root": str(args.root) if args.root else None,
              "view_roots": [str(p) for p in args.view_root or ()]}
    if (args.group or args.whole) and args.full_text is None:
        parser.error("--whole and --group require --full-text")
    if args.full_text is not None:
        if not args.full_text.strip() or args.full_text.splitlines() != [args.full_text]:
            parser.error("--full-text requires a nonempty single-line phrase")
        if (args.open_questions or args.types or args.status or args.source_kind or
                args.document or args.text is not None or args.audit or args.related):
            parser.error("--full-text cannot be combined with record filters")
        options = {**common, "full_text": args.full_text, "whole": args.whole, "group": args.group}
        try:
            scope = select_scope(args.input, args.root, args.view_root)
            envelope = search_lines(scope, args.full_text, options)
        except (OSError, ValueError) as error:
            envelope = result_envelope(options, operation=OPERATION, error=error)
        if args.format == "json":
            print(json.dumps(envelope, ensure_ascii=False))
        else:
            hits = envelope["result"].get("matches", [])
            if args.group:
                for group in envelope["result"].get("groups", []):
                    print(f"{group['document']} [{group['section'] or '-'}] lines: {group['lines']}")
            else:
                for hit in hits:
                    print(f"{hit['document']}:{hit['line']}: {hit['excerpt']}")
            print(f"Matching lines: {len(hits)}; coverage: Markdown source, no status inferred")
            for message in envelope["errors"]:
                print(f"CONTEXT_SEARCH_ERROR: {message}", file=sys.stderr)
        return 0 if envelope["complete"] else 1
    types = ["question"] if args.open_questions else args.types
    statuses = ["open", "deferred", "answered"] if args.open_questions else args.status
    options = {**common, "evidence": [str(p) for p in args.evidence or ()], "audit": args.audit, "related": args.related, "types": types, "statuses": statuses,
               "source_kinds": args.source_kind, "document": str(args.document) if args.document else None,
               "text": args.text}
    try:
        scope = select_scope(args.input, args.root, args.view_root)
        from context_links import Audit
        audit = Audit(scope, args.evidence) if args.audit else None
        index = Inventory.scan(scope.paths, review=audit)
        index.errors.extend(scope.coverage_errors())
        selected = [r for r in index.records if
                    (not types or r["type"] in types) and (not statuses or r["status"] in statuses)
                    and (not args.source_kind or any(p["kind"] in args.source_kind for p in r["provenance"]))
                    and (not args.document or matches_document(r, absolute(args.document)))
                    and (not args.text or args.text.casefold() in (r["id"] + " " + r["summary"]).casefold())]
        unindexed, unindexed_notices = index.unindexed, index.notices
        result = {"records": [summary(r) for r in selected],
                  "files_scanned": len(scope.paths), "records_scanned": len(index.records),
                  "coverage": "structured-records-only", "unindexed_files": unindexed,
                  "unindexed_notices": unindexed_notices, "skipped_links": scope.skipped_links,
                  "roots": list(map(str, scope.inputs)),
                  "superseded_by": {r["id"]: index.incoming[r["id"]] for r in selected
                                    if r["id"] in index.incoming}}
        if args.related:
            result["related_records"] = [summary(r) for r in index.related(selected)]
        if audit:
            result["audit"] = audit.result()
        warnings = [f"{len(unindexed)} files have no valid structured records; prose is not classified"] if unindexed else []
        if audit and audit.unknown:
            warnings.append(f"Review the roles of {len(audit.unknown)} unclassified local targets")
        if unindexed_notices:
            warnings.append(f"{len(unindexed_notices)} notices have no record metadata; inspect their content or linked record before classifying status")
        envelope = result_envelope(options, operation=OPERATION, result=result, errors=index.errors, warnings=warnings)
    except (OSError, ValueError) as error:
        envelope = result_envelope(options, operation=OPERATION, error=error)
    if args.format == "json":
        print(json.dumps(envelope, ensure_ascii=False))
    else:
        result = envelope["result"]
        for item in result.get("records", []) + result.get("related_records", []):
            print(f"{item['id']} [{item['type']}/{item['status']}] {item['summary']}")
            print(f"  Full context: {item['document']}:{item['line']}")
            if item.get("supersedes"):
                print(f"  Supersedes: {item['supersedes']}")
            if item["id"] in result.get("superseded_by", {}):
                print(f"  Check scope of incoming replacements: {result['superseded_by'][item['id']]}")
            for source in item["provenance"]:
                author = f" ({source['role']})" if source["kind"] == "dialogue" else ""
                print(f"  Source: {source['kind']}{author} {source['ref']} @ {source['revision'] or 'unknown revision'}; {source['locator']}")
        print(f"Records: {len(envelope['result'].get('records', []))}; coverage: structured records in selected files")
        if "audit" in result:
            print("Audit: " + json.dumps(result["audit"], ensure_ascii=False))
        for item in envelope["result"].get("unindexed_notices", []):
            print(f"Unindexed notice [{item['type']}/?] {item['summary']} @ {item['document']}:{item['line']}")
        for message in envelope["warnings"]:
            print(f"WARNING: {message}", file=sys.stderr)
        for message in envelope["errors"]:
            print(f"CONTEXT_INDEX_ERROR: {message}", file=sys.stderr)
    return 0 if envelope["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
