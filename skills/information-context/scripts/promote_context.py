"""Promote a single structured Markdown callout to a durable note, preserving its identity."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
import hashlib
import os
from pathlib import Path
from urllib.parse import quote

import yaml

from context_cli import execute
from context_links import local_target, markdown_links, verify_target, view_conflicts
from context_markup import POINTER_LABEL, QUOTE, agent_regions, removable_end
from context_records import Inventory, read_document, read_notices
from context_support import (absolute, documents, input_path, locked_paths, replace_locked,
                             under, write_new_file)
from document_metadata import CONTEXT_FIELDS


def relative_ref(ref, source, destination, allowed, read):
    """Preserve the resolved target when the containing document changes."""
    if ("://" in ref and not ref.lower().startswith("file:")) or ref.startswith(("task:", "urn:")):
        return ref
    location = verify_target(source, ref, allowed, read)
    if not location:
        raise ValueError("Unsupported reference format; preserve this notice manually")
    path, fragment = location
    relative = Path(os.path.relpath(path, destination.parent)).as_posix()
    updated = quote(relative, safe="/.-_~") + ("#" + quote(fragment, safe="-._~") if fragment else "")
    if local_target(destination, updated) != location:
        raise ValueError("Cannot preserve the exact local target")
    return updated


def make_note(record, body, source, target, allowed, read):
    fields = {k.replace("-", "_") for k in CONTEXT_FIELDS}
    if set(record) - fields - {"line", "document", "schema_version"}:
        raise ValueError("Extended record fields require manual transfer")
    def rebase(ref):
        return relative_ref(ref, source, target, allowed, read)
    for link in markdown_links(body):
        if local_target(source, link) is not None:
            raise ValueError("Review local links in the notice body before promotion")
    result = {k: v for k, v in record.items() if k in fields}
    result["applies_to"] = [rebase(ref) for ref in record["applies_to"]]
    result["provenance"] = []
    for src in record["provenance"]:
        src = dict(src)
        if src["kind"] in {"document", "code", "observation"}:
            src["ref"] = rebase(src["ref"])
        else:
            location = local_target(source, src["ref"])
            if location is not None and location[0] in allowed:
                src["ref"] = rebase(src["ref"])
        result["provenance"].append(src)
    metadata = {"document-role": "context"}
    metadata.update({"context-" + k.replace("_", "-"): v for k, v in result.items()})
    payload = yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False, width=1000)
    text = "---\n" + payload + "---\n# " + record["summary"] + "\n\n" + body
    records, errors, unindexed = read_document(text, target)
    if errors or unindexed or len(records) != 1 or any(records[0].get(k) != v for k, v in result.items()):
        raise ValueError("Destination cannot represent the original record safely")
    return text.encode("utf-8")


def split_notice(text, item, source, dest, detach):
    lines = text.removeprefix("\ufeff").splitlines(keepends=True)
    region = next(r for r in agent_regions(text) if r.start == item["line"] - 1)
    section = lines[region.start:region.end]
    newline = "\r\n" if section[0].endswith("\r\n") else "\r" if section[0].endswith("\r") else "\n"
    body = []
    for line in section[1:]:
        stripped = line.rstrip("\r\n")
        content = QUOTE.fullmatch(stripped)[1]
        if content.strip().startswith("<!-- task-context "):
            continue
        body.append(content + line[len(stripped):])
    if sum("<!-- task-context " in line for line in section) != 1:
        raise ValueError("Ambiguous embedded metadata in the body")
    name = quote(Path(os.path.relpath(dest, source.parent)).as_posix(), safe="/.-_~")
    pointer = [] if detach else [section[0], f"> [{POINTER_LABEL}{item['id']}]({name})" + newline]
    end = removable_end(lines, region) if detach else region.end
    lines[region.start:end] = pointer
    revised = ("\ufeff" if text.startswith("\ufeff") else "") + "".join(lines)
    return revised, "".join(body)


def digest(*values):
    h = hashlib.sha256()
    for value in values:
        data = value if isinstance(value, bytes) else str(value).encode("utf-8")
        h.update(len(data).to_bytes(8, "big") + data)
    return h.hexdigest()


def promote(args):
    source, target = input_path(args.input), absolute(args.output)
    if (not args.output.is_absolute() or source == target or not source.is_file()
            or any(p.suffix.casefold() not in (".md", ".markdown") for p in (source, target))):
        raise ValueError("Choose distinct Markdown files and an absolute --output")
    root = input_path(args.root)
    store = input_path(args.store_root) if args.store_root else root
    views = tuple(absolute(p) for p in args.view_root or ())
    if (not root.is_dir() or not store.is_dir() or not source.is_relative_to(root)
            or not target.is_relative_to(store) or ".git" in target.parts
            or under(source, views) or under(target, views)):
        raise ValueError("Paths must stay inside the declared roots and outside derived views")
    if input_path(args.output.parent) != target.parent:
        raise ValueError("Invalid destination directory")
    with locked_paths([source, target, root, store]) if args.apply else nullcontext():
        paths, _ = documents([root, store] if root != store else [root], views=views)
        if source not in paths or target.is_symlink() or (target.exists() and target not in paths):
            raise ValueError("Invalid or unselected source or destination")
        original = input_path(source).read_bytes()
        current = input_path(target).read_bytes() if target.exists() else None
        text = original.decode("utf-8")
        items, errors, _ = read_notices(text, source)
        if view_conflicts(source, text, items, views):
            raise ValueError("Remove reverse links to derived views before transferring a record")
        selected = [r for r in items if r["id"] == args.id]
        idx = Inventory.scan([p for p in paths if p != target])
        if errors or idx.errors:
            raise ValueError((errors or idx.errors)[0])
        base = digest(source, target, root, store, args.id, args.detach, *views)
        if not selected and current is not None and args.apply:
            previous, _, _ = args.apply.partition(".")
            if args.apply == previous + "." + digest(base, previous, original, current):
                check = Inventory.scan(paths)
                check_destination(check, args.id, target)
                return {"id": args.id, "state": "already-applied", "files_written": 0}
        if len(selected) != 1:
            raise ValueError("Expected exactly one full callout with this ID in the source")
        item = selected[0]
        revised, body = split_notice(text, item, source, target, args.detach)
        def read(p):
            return revised if p == source else input_path(p).read_text(encoding="utf-8")
        desired = make_note(item, body, source, target, set(paths) - {target}, read)
        if view_conflicts(target, desired.decode("utf-8"), [], views):
            raise ValueError("The proposed record contains a reference to a derived view")
        changes = revised.encode("utf-8")
        prior = digest(original)
        token = prior + "." + digest(base, prior, changes, desired)
        if current is not None and current != desired:
            raise ValueError("Destination differs from the proposed record; keep both versions and reconcile")
        if args.check:
            return {"id": args.id, "state": "resume" if current is not None else "preview",
                    "token": token, "source_line": item["line"], "destination": str(target),
                    "keep_pointer": not args.detach, "files_written": 0}
        if token != args.apply:
            raise ValueError("The reviewed change is stale. No file was replaced")
        if current is None:
            write_new_file(target, desired)
        if input_path(target).read_bytes() != desired:
            raise ValueError("Destination changed before detachment")
        replace_locked(source, changes, original)
        if input_path(target).read_bytes() != desired:
            raise ValueError("Destination changed after detachment")
        check = Inventory.scan(sorted(set(paths) | {target}))
        check_destination(check, args.id, target)
        return {"id": args.id, "state": "applied", "destination": str(target),
                "files_written": 1 + int(current is None),
                "bytes_written": len(changes) + (len(desired) if current is None else 0)}


def check_destination(check, key, target):
    matches = [r["document"] for r in check.records if r["id"] == key]
    if check.errors or matches != [str(target)]:
        raise ValueError("Review the final record and source; uniqueness could not be established")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--input", type=Path, required=True, help="Source Markdown document")
    parser.add_argument("--output", type=Path, required=True, help="Absolute destination in an existing folder")
    parser.add_argument("--id", required=True, help="ID of the embedded record")
    parser.add_argument("--root", type=Path, required=True, help="Authorized source and uniqueness scope")
    parser.add_argument("--store-root", type=Path, help="Additional authorized note root if separate")
    parser.add_argument("--view-root", action="append", type=Path, help="Exclude known derived views")
    parser.add_argument("--detach", action="store_true", help="Remove the notice without leaving a pointer")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Review and obtain a version-bound token without writing")
    mode.add_argument("--apply", metavar="TOKEN", help="Apply or resume exactly the reviewed transition")
    return execute(parser, "task-context.promote", argv, promote,
                   defaults={"detach": False, "store_root": "root"},
                   effects=["--apply publishes the note, verifies it, then replaces one original under local locks"],
                   recovery="Recheck both paths. Resume only if the new note and original agree; keep conflicting copies.")


if __name__ == "__main__":
    raise SystemExit(main())
