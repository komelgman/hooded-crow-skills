"""Show changes in allowed Markdown files. Acknowledge only reviewed file versions per dialogue."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path

from context_cli import execute
from context_git import GitHistory
from context_markup import headings
from context_records import read_document
from context_support import (input_path, locked_paths, replace_locked, select_scope,
                             under, write_new_file)


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def fingerprint(value):
    return hashlib.sha256(encode(value)).hexdigest()


def identity(path):
    directory = path if path.is_dir() else path.parent
    stat = directory.stat()
    return [str(path), stat.st_dev, stat.st_ino]


def read_state(path, scope_id):
    if path.is_symlink():
        raise ValueError("Invalid linked checkpoint")
    if not path.exists():
        return None, {}
    raw = input_path(path).read_bytes()
    snapshot = json.loads(raw.decode("utf-8"))
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != 1
            or snapshot.get("scope") != scope_id or not isinstance(snapshot.get("files"), dict)
            or any(not isinstance(item, dict) or not isinstance(item.get("sections"), dict)
                   or ("head" in item and not isinstance(item["head"], str))
                   or not isinstance(item.get("content"), str) for item in snapshot["files"].values())):
        raise ValueError("Invalid checkpoint or incompatible scope; keep it separate and review again")
    return raw, snapshot["files"]


def observe(path, previous, history):
    raw = input_path(path).read_bytes()
    text = raw.decode("utf-8-sig")
    parts, sections = {}, []
    lines = text.splitlines(keepends=True)
    titles = headings(text)
    if not titles or titles[0]["line"] > 1:
        titles.insert(0, {"line": 1, "anchor": "", "title": None})
    for i, section in enumerate(titles):
        start = section["line"] - 1
        end = titles[i + 1]["line"] - 1 if i + 1 < len(titles) else len(lines)
        key = fingerprint(section["anchor"])
        parts[key] = fingerprint(lines[start:end])
        if parts[key] != previous.get("sections", {}).get(key):
            sections.append({"line": section["line"], "title": section["title"]})
    data = {"content": hashlib.sha256(raw).hexdigest(), "sections": parts}
    item = {"document": str(path), "sections": sections,
            "missing_sections": len(previous.get("sections", {}).keys() - parts.keys())}
    signals = []
    if not previous:
        signals.append("unseen")
    elif data["content"] != previous["content"]:
        signals.append("content")
    if history:
        git_data, item["git"] = history.snapshot(path, raw)
        if previous:
            if git_data["index"] != previous.get("index"):
                signals.append("index")
            event = history.events.get(path)
            if event:
                signals.append(event)
        data.update(git_data)
    if signals:
        records, errors, _ = read_document(text, path)
        if errors:
            raise ValueError("Check invalid record markup before acknowledging")
        item["record_ids_in_file"] = [r["id"] for r in records]
        item["signals"] = signals
    return data, item


def changes(args):
    scope = select_scope(args.input, args.root, args.view_root, allow_empty=True)
    directory = input_path(args.state_dir)
    if (not directory.is_dir() or directory.is_relative_to(scope.base)
            or under(directory, scope.views) or ".git" in directory.parts):
        raise ValueError("Use an existing private state directory outside the selected source root")
    if not args.dialog.strip() or not args.task.strip():
        raise ValueError("Provide nonempty dialogue and task identifiers")
    scope_id = fingerprint([identity(scope.base), [identity(p) for p in scope.inputs],
                            sorted(map(str, scope.views)), args.dialog, args.task, args.access_version, args.git])
    path = directory / (scope_id + ".json")
    history = GitHistory(scope.base) if args.git else None
    with locked_paths([path]) if args.ack else nullcontext():
        before, seen = read_state(path, scope_id)
        names = {source: fingerprint(str(source)) for source in scope.paths}
        if history:
            history.load(scope.paths)
            history.compare_history((source, seen[key].get("head")) for source, key in names.items()
                                    if key in seen)
        missing = set(seen)
        results, errors, pending = [], scope.coverage_errors(), {}
        for source, name in names.items():
            missing.discard(name)
            previous = seen.get(name, {})
            try:
                current, item = observe(source, previous, history)
            except (OSError, ValueError):
                errors.append(f"{source}: unreadable document or invalid markup. No acknowledgement.")
                continue
            if "signals" not in item:
                continue
            token = fingerprint([scope_id, name, previous, current])
            item["token"] = token
            pending[token] = (name, current)
            results.append(item)
        if errors:
            # Partial discovery cannot prove a deletion.
            missing.clear()
        removed = fingerprint([scope_id, sorted((k, seen[k]) for k in missing)]) if missing else None
        requested = set(args.ack or ())
        if requested - pending.keys() - {removed}:
            raise ValueError("Unknown, stale or out-of-scope token. Review current changes before acknowledging.")
        report = {"baseline": "new-scope" if before is None else "checkpoint",
                  "files_scanned": len(scope.paths), "changes": results,
                  "missing_count": len(missing), "missing_token": removed,
                  "skipped_links": scope.skipped_links, "acknowledged": len(requested),
                  "files_written": 0, "source": "working-files", "git_history": bool(history)}
        if errors:
            report["_errors"] = errors
        if requested:
            for item in results:
                item["acknowledged"] = item["token"] in requested
            for token in requested:
                if token == removed:
                    for key in missing:
                        del seen[key]
                else:
                    name, current = pending[token]
                    seen[name] = current
            payload = encode({"schema": 1, "scope": scope_id, "files": seen}) + b"\n"
            if before is None:
                write_new_file(path, payload)
            else:
                replace_locked(path, payload, before)
            report.update(files_written=1, bytes_written=len(payload))
        return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--input", type=Path, action="extend", nargs="+", required=True)
    parser.add_argument("--root", type=Path, required=True, help="Permitted source boundary")
    parser.add_argument("--view-root", action="append", type=Path, help="Exclude a declared view or its directory")
    parser.add_argument("--state-dir", type=Path, required=True, help="Private directory outside the source root")
    parser.add_argument("--dialog", required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--access-version", default="", help="New value when permissions or audience change")
    parser.add_argument("--git", action="store_true", help="Also compare HEAD, index and intervening local commits")
    parser.add_argument("--ack", action="append", metavar="TOKEN", help="Record a reviewed file version, repeatable")
    return execute(parser, "task-context.changes", argv, changes,
                   defaults={"git": False, "ack": [], "access_version": ""},
                   effects=["Read only unless --ack writes a private checkpoint. No source, index or Git ref changes."])


if __name__ == "__main__":
    raise SystemExit(main())
