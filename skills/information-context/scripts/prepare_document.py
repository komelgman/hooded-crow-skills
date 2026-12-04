"""Add a removable discovery notice and navigation for documents over 100 lines."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote, urlsplit

from context_markup import FENCE, agent_regions
from context_support import input_path, result_envelope, write_new_file, write_updated_file
from document_metadata import document_role, frontmatter_end


OPERATION = "task-context.prepare-document"
NAVIGATION_THRESHOLD = 100


def plain_title(value: str) -> str:
    value = re.sub(r"!?\[([^]]+)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"<[^>]*>", "", value)
    value = re.sub(r"(?<!\w)(_+)(\S(?:.*?\S)?)\1(?!\w)", r"\2", value)
    return re.sub(r"[`*]", "", value).strip()


def headings(text: str) -> list[dict]:
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    lines = text[len(bom):].splitlines(keepends=True)
    prefix = frontmatter_end(lines)
    fence, previous = None, None
    result, used = [], set()
    for index, line in enumerate(lines):
        if index < prefix:
            previous = None
            continue
        content = line.rstrip("\r\n")
        candidate = FENCE.fullmatch(content)
        if fence is not None:
            if candidate and candidate[1][0] == fence[0] and len(candidate[1]) >= fence[1] and not candidate[2].strip():
                fence = None
            previous = None
            continue
        if candidate and (candidate[1][0] != "`" or "`" not in candidate[2]):
            fence = candidate[1][0], len(candidate[1])
            previous = None
            continue
        match = re.fullmatch(r" {0,3}(#{1,6})(?:[ \t]+(.*)|[ \t]*)", content)
        underline = re.fullmatch(r" {0,3}(=+|-+)[ \t]*", content)
        if match:
            level, title, number = len(match[1]), re.sub(r"[ \t]+#+[ \t]*$", "", match[2] or ""), index + 1
        elif underline and previous is not None:
            level, title, number = (1 if underline[1][0] == "=" else 2), previous[1], previous[0]
        else:
            previous = (index + 1, content.strip()) if content.strip() and not content.startswith((" ", "\t", ">", "<")) else None
            continue
        previous = None
        title = plain_title(title)
        slug = re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
        if not slug:
            continue
        anchor, suffix = slug, 0
        while anchor in used:
            suffix += 1
            anchor = f"{slug}-{suffix}"
        used.add(anchor)
        result.append({"level": level, "title": title, "anchor": anchor, "line": number})
    return result


def context_link(ref: str, source: Path, output: Path) -> str:
    if not ref.strip() or "\n" in ref or "\r" in ref:
        raise ValueError("--context must be one nonempty document reference")
    parsed = urlsplit(ref)
    if parsed.scheme in ("https", "http"):
        if not parsed.netloc:
            raise ValueError("--context URL must include a host")
        return quote(ref, safe=":/?=&%#.-_~")
    path, separator, fragment = ref.partition("#")
    target = (source.parent / path).resolve(strict=True) if path else source
    if not target.is_file():
        raise ValueError("--context must point to a full-context document")
    relative = os.path.relpath(target, output.parent).replace(os.sep, "/")
    return quote(relative, safe="/.-_~") + ("#" + quote(fragment, safe="-._~") if separator else "")


def prepare(text: str, summary: str, ref: str,
            max_depth=3, max_items=30, link_style="markdown") -> tuple[str, dict]:
    if not summary.strip() or "\n" in summary or "\r" in summary:
        raise ValueError("--summary must be a nonempty single-line description")
    if link_style not in ("markdown", "obsidian"):
        raise ValueError("link_style must be markdown or obsidian")
    document_role(text)
    regions = [r for r in agent_regions(text) if r.is_navigation]
    if len(regions) > 1:
        raise ValueError("Multiple document-map regions; resolve the duplicate maps before updating")
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    lines = text[len(bom):].splitlines(keepends=True)
    if regions:
        region = regions[0]
        del lines[region.start:region.end]
    working = bom + "".join(lines)
    prefix = frontmatter_end(lines)
    line_count = len(working.splitlines())
    needs_navigation = line_count > NAVIGATION_THRESHOLD
    all_headings = headings(working) if needs_navigation else []
    entries = [h for h in all_headings if h["level"] <= max_depth]
    if needs_navigation and not entries:
        raise ValueError(f"Document exceeds {NAVIGATION_THRESHOLD} lines without usable headings; add sections or increase --max-depth")
    shown = entries[:max_items]
    title_counts = Counter(item["title"].casefold() for item in all_headings)
    ambiguous = (sum(title_counts[item["title"].casefold()] > 1 for item in shown)
                 if link_style == "obsidian" else 0)
    newline = next(("\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else "\r"
                    for line in lines if line.endswith(("\r", "\n"))), "\n")

    def render(offset):
        notice = ["> [!agent-navigation]- О документе", f"> {summary.strip()}",
                  f"> [Записи и источники](<{ref}>)"]
        if needs_navigation:
            notice.extend([">", "> **Навигация:**"])
            for item in shown:
                label = item["title"].replace("[", "\\[").replace("]", "\\]")
                if link_style == "obsidian" and title_counts[item["title"].casefold()] > 1:
                    notice.append(f"> - {label} — строка {item['line'] + offset} (повторяющийся заголовок)")
                else:
                    anchor = quote(item["title"], safe="-._~") if link_style == "obsidian" else item["anchor"]
                    notice.append(f"> - [{label}](#{anchor}) — строка {item['line'] + offset}")
            if len(entries) > len(shown):
                notice.append(f"> Ещё {len(entries) - len(shown)} разделов: уточни карту через --max-depth / --max-items или поиск заголовков.")
        notice.append("")
        return notice

    offset = len(render(0))
    header = newline.join(render(offset)) + newline
    before = "".join(lines[:prefix])
    if before and not before.endswith(("\n", "\r")):
        before += newline
    prepared = bom + before + header + "".join(lines[prefix:])
    return prepared, {"source_lines": line_count, "navigation_required": needs_navigation,
                      "navigation_items": len(shown), "navigation_omitted": len(entries) - len(shown),
                      "navigation_ambiguous": ambiguous, "link_style": link_style,
                      "summary": summary.strip(), "context_ref": ref}


def describe() -> dict:
    return {"schema_version": "1.0", "operation": OPERATION,
            "arguments": [{"name": name} for name in ("--input", "--summary", "--context",
                          "--output", "--in-place", "--check", "--max-depth", "--max-items", "--link-style", "--format")],
            "defaults": {"navigation_threshold": NAVIGATION_THRESHOLD, "max_depth": 3, "max_items": 30,
                         "link_style": "markdown", "format": "text"},
            "side_effects": ["Creates --output or updates --input only with explicit --in-place; --check writes nothing"],
            "exit_codes": {"success": 0, "input_or_write_error": 1, "invalid_arguments": 2}}


def main(argv=None) -> int:
    from context_support import configure_stdio
    configure_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--summary", help="Brief content annotation adding details beyond the filename and main heading")
    parser.add_argument("--context", help="Local full-context document relative to input, or HTTP(S) URL")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path, help="Absolute path of a new working copy")
    mode.add_argument("--in-place", action="store_true", help="Explicitly update the selected input document")
    mode.add_argument("--check", action="store_true", help="Report the proposed map without writing")
    parser.add_argument("--max-depth", type=int, default=3)
    parser.add_argument("--max-items", type=int, default=30)
    parser.add_argument("--link-style", choices=("markdown", "obsidian"), default="markdown",
                        help="Heading fragments: GitHub-style slugs or URL-encoded Obsidian heading text")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--describe", action="store_true")
    args = parser.parse_args(argv)
    if args.describe:
        print(json.dumps(describe(), ensure_ascii=False))
        return 0
    if args.input is None or args.summary is None or args.context is None:
        parser.error("--input, --summary and --context are required")
    if not args.check and not args.in_place and args.output is None:
        parser.error("choose --check, --output or --in-place")
    if args.output is not None and not args.output.is_absolute():
        parser.error("--output must be absolute")
    if not 1 <= args.max_depth <= 6 or args.max_items < 1:
        parser.error("--max-depth must be 1..6; --max-items must be positive")
    options = {"input": str(args.input), "output": str(args.output) if args.output else None,
               "in_place": args.in_place, "check": args.check, "link_style": args.link_style}
    try:
        source = input_path(args.input)
        raw = source.read_bytes()
        target = args.output or source
        ref = context_link(args.context, source, target)
        text, details = prepare(raw.decode("utf-8"), args.summary, ref,
                                args.max_depth, args.max_items, args.link_style)
        data = text.encode("utf-8")
        changed = data != raw
        wrote = False
        if args.output is not None:
            write_new_file(args.output, data)
            wrote = True
        elif args.in_place and changed:
            write_updated_file(source, data, raw)
            wrote = True
        result = {**details, "input": str(source), "output": str(target) if not args.check else None,
                  "changed": changed, "mode": "check" if args.check else "in-place" if args.in_place else "write"}
        envelope = result_envelope(options, operation=OPERATION, result=result, size=len(data) if wrote else 0, count=int(wrote))
    except (OSError, ValueError) as error:
        envelope = result_envelope(options, operation=OPERATION, error=error)
    if args.format == "json":
        print(json.dumps(envelope, ensure_ascii=False))
    elif envelope["complete"]:
        print(f"Source lines: {result['source_lines']}; navigation: {result['navigation_items']}; mode: {result['mode']}")
    else:
        print(f"CONTEXT_MAP_ERROR: {envelope['errors'][0]}", file=sys.stderr)
    return 0 if envelope["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
