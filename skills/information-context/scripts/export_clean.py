"""Export a separate reader copy of selected Markdown documents."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from context_markup import inspect_document
from context_support import check_new_file, documents, result_envelope, write_new_file, write_tree
from reader_copy import collect_assets, reader_bytes, review_copy, verify_files


OPERATION = "task-context.export-clean"


def describe() -> dict:
    return {
        "schema_version": "1.0", "operation": OPERATION,
        "arguments": [
            {"name": "--input", "type": "path-list", "required": True},
            {"name": "--output", "type": "absolute-path", "required": False},
            {"name": "--output-root", "type": "absolute-path", "required": False},
            {"name": "--root", "type": "path", "required": False},
            {"name": "--check", "type": "boolean", "required": False},
            {"name": "--reader"}, {"name": "--asset"}, {"name": "--view-root"}, {"name": "--require"},
            {"name": "--format", "type": "enum", "choices": ["text", "json"]},
        ],
        "defaults": {"format": "text"},
        "side_effects": ["Creates a new file or document tree only in output modes; never modifies inputs"],
        "exit_codes": {"success": 0, "input_or_write_error": 1, "invalid_arguments": 2},
    }


def main(argv=None) -> int:
    from context_support import configure_stdio
    configure_stdio()
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False, epilog=(
        "Removes agent-* callouts and excludes files with document-role: context. "
        "Other notes are retained. Legacy task-context:agent-only:start/end wrappers are accepted for cleanup."))
    parser.add_argument("--input", type=Path, nargs="+", action="extend", help="Markdown files or directories; repeatable")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, help="Absolute path of a new file in an existing directory")
    mode.add_argument("--output-root", type=Path, help="Absolute path of a new directory for all selected documents")
    mode.add_argument("--check", action="store_true", help="Validate and count removable blocks without writing")
    parser.add_argument("--root", type=Path, help="Common source root for output paths; inferred when omitted")
    parser.add_argument("--reader", action="store_true", help="Check the reader manifest and remove IC properties")
    parser.add_argument("--asset", action="append", type=Path, help="Individual approved attachment (repeatable)")
    parser.add_argument("--view-root", action="append", type=Path, help="Exclude a declared view or its directory")
    parser.add_argument("--require", action="append", help="Required literal reader body text (repeatable)")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--describe", action="store_true", help="Print the no-side-effect JSON command description")
    args = parser.parse_args(argv)
    if args.describe:
        print(json.dumps(describe(), ensure_ascii=False))
        return 0
    if args.input is None:
        parser.error("--input is required")
    if not args.check and args.output is None and args.output_root is None:
        parser.error("choose --check, --output or --output-root")
    for flag, path in (("--output", args.output), ("--output-root", args.output_root)):
        if path is not None and not path.is_absolute():
            parser.error(f"{flag} must be absolute")
    if (args.asset or args.require) and not args.reader:
        parser.error("--asset and --require need --reader")
    if args.asset and args.output:
        parser.error("Use --output-root for an export with assets")
    options = {"input": [str(p) for p in args.input], "output": str(args.output) if args.output else None,
               "output_root": str(args.output_root) if args.output_root else None,
               "root": str(args.root) if args.root else None, "check": args.check}
    options.update(reader=args.reader, assets=[str(p) for p in args.asset or ()],
                   view_roots=[str(p) for p in args.view_root or ()], required_count=len(args.require or []))
    delivery = None
    try:
        selected, base = documents(args.input, args.root, args.view_root)
        if args.output is not None and len(selected) != 1:
            raise ValueError("--output requires exactly one document; use --output-root for multiple documents")
        if args.output_root is not None and any(
                p.is_dir() and args.output_root.resolve().is_relative_to(p.resolve()) for p in args.input):
            raise ValueError("--output-root must be outside the selected input directories")
        prepared, details = [], []
        for source in selected:
            doc = inspect_document(source)
            if doc.role == "context":
                details.append({"input": str(source), "output": None, "document_role": doc.role,
                                "excluded": True, "removed_blocks": 0, "changed": True})
                continue
            relative = source.relative_to(base)
            data = reader_bytes(doc) if args.reader else doc.cleaned
            prepared.append((relative, data))
            destination = args.output or (args.output_root / relative if args.output_root else None)
            details.append({"input": str(source), "output": str(destination) if destination else None,
                            "document_role": doc.role, "excluded": False,
                            "removed_blocks": doc.removed_blocks, "changed": doc.original != data})
        if args.reader:
            if args.output:
                if args.output.suffix.lower() not in (".md", ".markdown"):
                    raise ValueError("--reader --output needs a Markdown destination")
                prepared = [(Path(args.output.name), data) for _, data in prepared]
            files = dict(prepared)
            docs = set(files)
            files.update(collect_assets(base, args.asset, args.view_root))
            if len({str(p).casefold() for p in files}) != len(files):
                raise ValueError("Ambiguous names in a portable copy")
            prepared = list(files.items())
            delivery, problems = review_copy(files, docs, base, args.require)
            if problems:
                blocked = result_envelope(options, operation=OPERATION, errors=problems,
                                          result={"delivery": delivery, "files_written": 0})
                if args.format == "json":
                    print(json.dumps(blocked, ensure_ascii=False))
                else:
                    for problem in problems:
                        print(f"CONTEXT_EXPORT_ERROR: {problem}", file=sys.stderr)
                return 1
        if args.output is not None:
            if prepared:
                write_new_file(args.output, prepared[0][1])
            else:
                check_new_file(args.output)
        elif args.output_root is not None:
            write_tree(args.output_root, prepared)
        if args.reader and not args.check:
            verify_files(args.output.parent if args.output else args.output_root, files,
                         single=bool(args.output))
            delivery["state"] = "verified-files"
        result = {
            "mode": "check" if args.check else "write",
            "files_scanned": len(details), "documents": details,
            "excluded_documents": [item["input"] for item in details if item["excluded"]],
            "files_written": 0 if args.check else len(prepared),
            "removed_blocks": sum(item["removed_blocks"] for item in details),
            "changed": any(item["changed"] for item in details),
        }
        if delivery:
            result["delivery"] = delivery
        if len(details) == 1:
            result.update(input=details[0]["input"], output=details[0]["output"])
        envelope = result_envelope(options, operation=OPERATION, result=result,
                                   size=0 if args.check else sum(len(data) for _, data in prepared),
                                   count=0 if args.check else len(prepared))
    except (OSError, ValueError) as error:
        envelope = result_envelope(options, operation=OPERATION, error=error)
        if args.format == "json":
            print(json.dumps(envelope, ensure_ascii=False))
        else:
            print(f"CONTEXT_EXPORT_ERROR: {error}", file=sys.stderr)
        return 1
    if args.format == "json":
        print(json.dumps(envelope, ensure_ascii=False))
    elif args.check:
        print(f"Valid markup; files: {len(details)}; removable blocks: {result['removed_blocks']}; no files written")
    else:
        print(f"Selected: {len(details)}; saved files: {len(prepared)}; excluded context files: {len(result['excluded_documents'])}; removed blocks: {result['removed_blocks']}")
    if args.reader and args.format == "text":
        print(f"Reader: {delivery['state']}; content review required; "
              f"external links not fetched: {delivery['external_links_unverified']}; "
              f"assets to review: {len(delivery['assets_to_review'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
