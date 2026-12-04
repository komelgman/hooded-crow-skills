"""Remove agent-only blocks in place from selected Markdown documents."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from context_markup import inspect_document
from context_support import documents, result_envelope, write_updated_file


OPERATION = "task-context.clean"


def describe() -> dict:
    return {
        "schema_version": "1.0", "operation": OPERATION,
        "arguments": [
            {"name": "--input", "type": "path-list", "required": True},
            {"name": "--check", "type": "boolean"},
            {"name": "--in-place", "type": "boolean"},
            {"name": "--root", "type": "path"},
            {"name": "--format", "type": "enum", "choices": ["text", "json"]},
        ],
        "defaults": {"format": "text"},
        "side_effects": [
            "--check previews all selected files. Explicit --in-place updates only files with removable blocks.",
            "Whole document-role: context files are skipped. Use export_clean.py for a separate reader copy.",
        ],
        "exit_codes": {"success": 0, "input_or_write_error": 1, "invalid_arguments": 2},
    }


def run(inputs: list[Path], root: Path | None, check: bool) -> dict:
    options = {"input": [str(path) for path in inputs], "root": str(root) if root else None,
               "check": check, "in_place": not check}
    details, pending, skipped = [], [], []
    try:
        paths, _ = documents(inputs, root)
        for path in paths:
            doc = inspect_document(path)
            detail = {"input": str(path), "document_role": doc.role, "removable_blocks": doc.removed_blocks,
                      "state": "unchanged"}
            if doc.role == "context":
                detail["state"] = "kept-context"
                skipped.append(str(path))
            elif doc.removed_blocks:
                detail["state"] = "pending"
                pending.append((doc, detail))
            details.append(detail)
    except (OSError, ValueError) as error:
        return result_envelope(options, operation=OPERATION, error=error,
                               recovery="Fix the reported input and run --check again. No input was updated.")

    problems = []
    files_written = bytes_written = blocks_removed = 0
    if not check:
        for doc, detail in pending:
            try:
                write_updated_file(doc.path, doc.cleaned, doc.original)
            except (OSError, ValueError) as error:
                detail["state"] = "failed"
                problems.append(f"{doc.path}: {error}")
                break
            detail["state"] = "updated"
            files_written += 1
            bytes_written += len(doc.cleaned)
            blocks_removed += doc.removed_blocks

    result = {
        "mode": "check" if check else "in-place", "files_scanned": len(details), "documents": details,
        "files_to_update": len(pending), "files_written": files_written, "skipped_context_documents": skipped,
        "removable_blocks": sum(doc.removed_blocks for doc, _ in pending), "removed_blocks": blocks_removed,
        "changed": bool(pending) if check else bool(files_written),
    }
    return result_envelope(options, operation=OPERATION, result=result, errors=problems,
                           count=files_written, size=bytes_written,
                           recovery="Review failed and pending paths, then run --check on the current files before retrying.")


def main(argv=None) -> int:
    from context_support import configure_stdio
    configure_stdio()
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False,
                                     epilog="Use export_clean.py --output or --output-root to create a separate copy.")
    parser.add_argument("--input", type=Path, nargs="+", action="extend", help="Markdown files or directories; repeatable")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Show which blocks would be removed without writing")
    mode.add_argument("--in-place", action="store_true", help="Apply cleanup to the selected source documents")
    parser.add_argument("--root", type=Path, help="Optional directory containing every selected document")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--describe", action="store_true", help="Print the JSON command description without reading inputs")
    arguments = list(sys.argv[1:] if argv is None else argv)
    if any(arg.split("=", 1)[0] in ("--output", "--output-root") for arg in arguments):
        parser.error("use export_clean.py with --output or --output-root to create a copy")
    args = parser.parse_args(arguments)
    if args.describe:
        print(json.dumps(describe(), ensure_ascii=False))
        return 0
    if not args.input:
        parser.error("--input is required")
    if not (args.check or args.in_place):
        parser.error("choose --check to preview or --in-place to update sources")

    envelope = run(args.input, args.root, args.check)
    if args.format == "json":
        print(json.dumps(envelope, ensure_ascii=False))
    else:
        result = envelope["result"]
        for item in result.get("documents", []):
            print(f"{item['state']}: {item['input']} ({item['removable_blocks']} removable blocks)")
        if result:
            print(f"Files to update: {result['files_to_update']}; files written: {result['files_written']}; "
                  f"context sources kept: {len(result['skipped_context_documents'])}")
        for error in envelope["errors"]:
            print(f"CONTEXT_CLEANUP_ERROR: {error}", file=sys.stderr)
        if envelope["errors"]:
            print(envelope["next_action"]["reason"], file=sys.stderr)
    return 0 if envelope["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
