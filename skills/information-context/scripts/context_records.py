"""Shared record validation and reading for all Markdown representations."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import re
from urllib.parse import unquote

from context_markup import CALLOUT, FENCE, QUOTE, agent_regions
from context_support import absolute, input_path
from document_metadata import CONTEXT_FIELDS, document_properties, document_role, frontmatter_end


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
        local = note.parent / unquote(target) if target else note
        if absolute(local) == document:
            return True
    return False


def read_document(text: str, path: Path):
    role = document_role(text)
    records, errors = read_records(text, path)
    notices, problems, unindexed = read_notices(text, path)
    return ([{**record, "document_role": role} for record in records + notices],
            errors + problems, unindexed)


@dataclass
class Inventory:
    records: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    unindexed: list[str] = field(default_factory=list)
    notices: list[dict] = field(default_factory=list)
    incoming: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))

    @classmethod
    def scan(cls, paths, *, review=None):
        data = cls()
        seen = {}
        for path in paths:
            try:
                text = input_path(path).read_bytes().decode("utf-8")
                items, errors, notices = read_document(text, path)
                data.notices.extend(notices)
                if review is not None:
                    errors.extend(review(path, text, items))
            except (OSError, ValueError) as error:
                items, errors = [], [f"{path}: {error}"]
            data.errors.extend(errors)
            if not items:
                data.unindexed.append(str(path))
            for item in items:
                key = item["id"]
                here = f"{path}:{item['line']}"
                if key in seen:
                    data.errors.append(f"Duplicate record id {key}: {seen[key]} and {here}")
                seen[key] = here
                data.records.append(item)
                if item.get("supersedes"):
                    data.incoming[item["supersedes"]].append(key)
        return data

    def related(self, matches):
        """Expand only the matching components. Never infer cancellation from an edge."""
        records = {r["id"]: r for r in self.records}
        original = {r["id"] for r in matches}
        todo, visited = list(original), set()
        while todo:
            key = todo.pop()
            if key in visited:
                continue
            visited.add(key)
            todo.extend(self.incoming.get(key, ()))
            older = records[key].get("supersedes")
            if older:
                if older in records:
                    todo.append(older)
                else:
                    self.errors.append(f"{key} points to a missing superseded record: {older}")
        # Each node has at most one outgoing edge. Avoid recursion for long histories.
        done = set()
        for key in sorted(visited):
            path = set()
            while key in visited and key not in done:
                if key in path:
                    self.errors.append(f"Replacement cycle at {key}")
                    break
                path.add(key)
                key = records[key].get("supersedes")
            done.update(path)
        visited.difference_update(original)
        return [r for r in self.records if r["id"] in visited]


def summary(record):
    fields = ("id", "type", "status", "summary", "applies_to", "document", "line",
              "document_role", "supersedes")
    result = {k: record[k] for k in fields if k in record}
    result["provenance"] = []
    for source in record["provenance"]:
        pointer = {k: source[k] for k in ("kind", "ref", "locator", "revision")}
        if source["kind"] == "dialogue":
            pointer["role"] = source["role"]
        result["provenance"].append(pointer)
    return result
