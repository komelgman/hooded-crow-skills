"""Check Java anchors or create a separate working or clean copy of one source file."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from context_cli import execute
from context_git import GitHistory
from context_links import local_target, view_conflicts
from context_records import read_document
from context_support import absolute, input_path, under, write_new_file
from document_metadata import document_role, frontmatter_end
from java_markers import clean, insert, inspect


def binding(note, data, source, methods, revision):
    text = data.decode("utf-8-sig")
    records, errors, unindexed = read_document(text, note)
    if (errors or unindexed or len(records) != 1 or records[0]["line"] != 1
            or document_role(text) != "context"):
        raise ValueError("Provide one complete standalone context record in each note")
    record = records[0]
    targets = [local_target(note, ref) for ref in record["applies_to"]]
    symbols = [t[1] for t in targets if t and t[0] == source]
    if len(symbols) != 1 or symbols[0] not in methods:
        raise ValueError("Expected one exact source path, class and method signature per record")
    symbol = symbols[0]
    evidence = [s for s in record["provenance"]
                if s["kind"] == "code" and local_target(note, s["ref"]) == (source, "")
                and s["locator"] == symbol]
    if len(evidence) != 1 or evidence[0]["revision"] != revision:
        raise ValueError("Check code source, signature and revision against the complete clean file")
    lines = text.splitlines()
    body = "\n".join(lines[frontmatter_end(lines):])
    return record["id"], (symbol, record["summary"], body)


def verify(markers, notes):
    for marker in markers:
        if marker.key not in notes:
            raise ValueError("Missing external record for a Java comment")
        symbol, summary, body = notes[marker.key]
        if marker.symbol != symbol:
            raise ValueError("Comment is attached to a different method")
        if not marker.body.strip() or (marker.body != summary and
                                      "\n" + marker.body + "\n" not in "\n" + body + "\n"):
            raise ValueError("Save the complete comment in the external note before removal")


def check_release(args, views):
    if not (args.check and args.git_root and (args.staged or args.since)):
        raise ValueError("Use --check with --git-root and either --staged or --since")
    if args.context or args.insert is not None or args.source:
        raise ValueError("Inspect Git versions separately from working copies and external records")
    root = input_path(args.git_root)
    path = absolute(args.input)
    if (path.suffix != ".java" or not path.is_relative_to(root) or ".git" in path.parts
            or under(path, views)):
        raise ValueError("Choose one authorized Java path within the selected worktree")
    history = GitHistory(root)
    count = 0
    for where, data in history.release_versions(path, staged=args.staged, since=args.since):
        try:
            _, markers = inspect(data)
            if markers:
                raise ValueError("Temporary Java markers remain")
        except ValueError as exc:
            raise ValueError(f"{where}: {exc}") from exc
        count += 1
    return {"versions_checked": count, "files_written": 0, "markers": [],
            "checked_path": str(path), "scope": "index" if args.staged else "commit-range",
            "head": history.head}


def process(args):
    views = tuple(absolute(p) for p in args.view_root or ())
    if args.git_root or args.staged or args.since is not None:
        return check_release(args, views)
    snapshots = {}

    def read(raw, suffixes):
        path = input_path(raw)
        if under(path, views) or ".git" in path.parts or path.suffix.casefold() not in suffixes:
            raise ValueError("Select the original file of the requested type outside derived views")
        if path not in snapshots:
            snapshots[path] = path.read_bytes()
        return path, snapshots[path]

    source, code = read(args.input, (".java",))
    methods, markers = inspect(code)
    bare = clean(code, markers)
    if markers:
        clean_methods, remaining = inspect(bare)
        if remaining or clean_methods.keys() != methods.keys():
            raise ValueError("Removal would change the set of declarations or leave markers")
    if args.source:
        source, original = read(args.source, (".java",))
        if original != bare and original != code:
            raise ValueError("Original source and selected copy have diverged")
    revision = "sha256:" + hashlib.sha256(bare).hexdigest()
    notes = {}
    for raw in args.context or ():
        note, data = read(raw, (".md", ".markdown"))
        if view_conflicts(note, data.decode("utf-8-sig"), [], views):
            raise ValueError("A Java note must not link to a derived view")
        key, info = binding(note, data, source, methods, revision)
        if key in notes:
            raise ValueError("Duplicate record ID")
        notes[key] = info
    verify(markers, notes)
    proposed = bare
    if args.insert is not None:
        if args.insert not in notes:
            raise ValueError("Provide the matching external record to insert")
        symbol, summary, _ = notes[args.insert]
        if len(summary.splitlines()) != 1 or "\n" in summary or "\r" in summary or "[ic:" in summary.casefold():
            raise ValueError("Insert only one ordinary summary line")
        if any(m.symbol == symbol or m.key == args.insert for m in markers):
            raise ValueError("This method or ID already has a marker")
        proposed = insert(code, methods[symbol], args.insert, summary)
        updated, after = inspect(proposed)
        if updated.keys() != methods.keys() or len(after) != len(markers) + 1 or clean(proposed, after) != bare:
            raise ValueError("The proposed comment did not round-trip")
        verify(after, notes)
    result = {"revision": revision, "symbols": sorted(methods), "bindings": sorted(notes),
              "markers": [m.key for m in markers], "files_written": 0,
              "action": "insert" if args.insert is not None else "clean"}
    if args.output:
        destination = absolute(args.output)
        if (not args.output.is_absolute() or destination.suffix != ".java" or under(destination, views)
                or ".git" in destination.parts or input_path(args.output.parent) != destination.parent):
            raise ValueError("Use a new absolute .java destination outside derived views")
        if any(input_path(p).read_bytes() != data for p, data in snapshots.items()):
            raise ValueError("An input changed; review the new file before copying")
        write_new_file(destination, proposed)
        if input_path(destination).read_bytes() != proposed:
            raise ValueError("Review the new copy; its contents have changed")
        result.update(files_written=1, bytes_written=len(proposed), output=str(destination))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--input", type=Path, required=True, help="Java file to inspect or copy")
    parser.add_argument("--source", type=Path, help="Original source path when processing a separate copy")
    parser.add_argument("--context", type=Path, action="append", help="Standalone note, repeat once per ID")
    parser.add_argument("--view-root", action="append", type=Path, help="Exclude known derived views")
    parser.add_argument("--insert", metavar="ID", help="Create one local comment from the linked record")
    parser.add_argument("--git-root", type=Path, help="Permitted local repository for a release check")
    git = parser.add_mutually_exclusive_group()
    git.add_argument("--staged", action="store_true", help="Check this Java path in the index only")
    git.add_argument("--since", metavar="COMMIT", help="Check this path at HEAD and in the range COMMIT..HEAD")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Inspect or preview without copying")
    mode.add_argument("--output", type=Path, help="New absolute .java file in an existing directory")
    return execute(parser, "task-context.java", argv, process,
                   effects=["--output creates a separate Java copy. Existing files are never replaced."],
                   recovery="Recheck the file, method, clean revision and external record. Keep uncertain comments.")


if __name__ == "__main__":
    raise SystemExit(main())
