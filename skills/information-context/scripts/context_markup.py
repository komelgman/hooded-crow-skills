"""Identify explicitly marked Markdown regions shared by navigation, cleanup and export."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from document_metadata import document_role, frontmatter_end


MARKER = re.compile(r"^ {0,3}<!-- task-context:agent-only:(start(?: id=([a-z0-9-]+))?|end) -->[ \t]*$")
RESERVED = re.compile(r"^ {0,3}<!--\s*task-context:")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
QUOTE = re.compile(r"^ {0,3}>[ \t]?(.*)$")
CALLOUT = re.compile(r"^ {0,3}>[ \t]?\[!([A-Za-z0-9-]+)\][+-]?(?:[ \t]+(.*))?$", re.I)
NESTED_CALLOUT = re.compile(r"^(?: {0,3}>[ \t]?){2,}[ \t]*\[!([a-z0-9-]+)\][+-]?(?:[ \t].*)?$", re.I)


class ContextMarkupError(ValueError):
    """The explicit context delimiters cannot be safely paired."""


@dataclass(frozen=True)
class Cleaned:
    text: str
    removed_blocks: int


@dataclass(frozen=True)
class Region:
    start: int
    end: int
    is_navigation: bool = False


def quote_end(lines: list[str], start: int, agent: bool) -> int:
    """Keep reader quotations intact. A new header can end a removable callout."""
    fence = None
    for pos in range(start, len(lines)):
        line = lines[pos].rstrip("\r\n")
        quote = QUOTE.fullmatch(line)
        if not quote:
            return pos
        delimiter = FENCE.fullmatch(quote[1])
        if fence is not None:
            if delimiter and delimiter[1][0] == fence[0] and len(delimiter[1]) >= fence[1] and not delimiter[2].strip():
                fence = None
            continue
        if delimiter and (delimiter[1][0] != "`" or "`" not in delimiter[2]):
            fence = delimiter[1][0], len(delimiter[1])
            continue
        if agent and pos != start and CALLOUT.fullmatch(line):
            return pos
        nested = NESTED_CALLOUT.fullmatch(line)
        if nested and nested[1].lower().startswith("agent-"):
            raise ContextMarkupError(f"Line {pos + 1}: agent callouts must be at the document's top level")
        if nested and agent:
            raise ContextMarkupError(f"Line {pos + 1}: move the reader callout outside the agent block before cleaning")
    return len(lines)


def agent_regions(text: str) -> list[Region]:
    """Return zero-based, end-exclusive ranges outside literal fenced code."""
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    body = text[len(bom):]
    fence: tuple[str, int] | None = None
    start_line: int | None = None
    legacy_navigation = False
    regions = []
    lines = body.splitlines(keepends=True)
    index = frontmatter_end(lines)
    while index < len(lines):
        line = lines[index]
        number = index + 1
        index += 1
        content = line.rstrip("\r\n")
        candidate = FENCE.fullmatch(content)
        if fence is not None:
            if (candidate and candidate[1][0] == fence[0]
                    and len(candidate[1]) >= fence[1] and not candidate[2].strip()):
                fence = None
            continue
        if candidate and (candidate[1][0] != "`" or "`" not in candidate[2]):
            fence = candidate[1][0], len(candidate[1])
            continue
        if QUOTE.fullmatch(content):
            callout = CALLOUT.fullmatch(content)
            kind = callout[1].lower() if callout else ""
            agent = kind.startswith("agent-")
            end = quote_end(lines, number - 1, agent)
            if agent:
                if start_line is not None:
                    raise ContextMarkupError(f"Line {number}: do not mix a legacy wrapper with an agent callout")
                if kind == "agent-":
                    raise ContextMarkupError(f"Line {number}: agent callout type is empty")
                if end < len(lines) and lines[end].strip() and not CALLOUT.fullmatch(lines[end].rstrip("\r\n")):
                    raise ContextMarkupError(f"Line {end + 1}: separate an agent callout from following text with a blank line")
                navigation = kind == "agent-navigation"
                # The generated navigation owns its one separator line for lossless updates.
                if navigation and end < len(lines) and lines[end] in ("\r\n", "\n", "\r"):
                    end += 1
                regions.append(Region(number - 1, end, navigation))
            index = end
            continue
        marker = MARKER.fullmatch(content)
        if marker:
            if marker[1].startswith("start"):
                if start_line is not None:
                    raise ContextMarkupError(f"Line {number}: nested agent-only block; first opened at line {start_line}")
                start_line = number
                legacy_navigation = marker[2] == "document-map"
            else:
                if start_line is None:
                    raise ContextMarkupError(f"Line {number}: agent-only end without a start")
                regions.append(Region(start_line - 1, number, legacy_navigation))
                start_line = None
        elif RESERVED.match(content):
            raise ContextMarkupError(f"Line {number}: invalid task-context marker; expected <!-- task-context:agent-only:start --> or <!-- task-context:agent-only:end -->")
    if start_line is not None:
        raise ContextMarkupError(f"Line {start_line}: agent-only block has no closing end marker outside code")
    return regions


POINTER_LABEL = "Полная запись · "


def removable_end(lines, region):
    """Include one redundant separator only when a neighbouring blank already remains."""
    end = region.end
    if (not region.is_navigation and end < len(lines) and not lines[end].strip()
            and (region.start == 0 or not lines[region.start - 1].strip())):
        end += 1
    return end


def clean_markdown(text: str) -> Cleaned:
    """Preserve all unmarked text, including literal delimiters in code."""
    regions = agent_regions(text)
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    lines = text[len(bom):].splitlines(keepends=True)
    output, cursor = [], 0
    for region in regions:
        output.extend(lines[cursor:region.start])
        cursor = region.end
    output.extend(lines[cursor:])
    return Cleaned(bom + "".join(output), len(regions))


@dataclass(frozen=True)
class CleanupDocument:
    path: Path
    role: str | None
    original: bytes
    cleaned: bytes
    removed_blocks: int


def inspect_document(path: Path) -> CleanupDocument:
    """Read one snapshot. Whole context notes are retained as sources."""
    original = path.read_bytes()
    try:
        text = original.decode("utf-8")
        role = document_role(text)
        if role == "context":
            return CleanupDocument(path, role, original, original, 0)
        cleaned = clean_markdown(text)
    except ValueError as error:
        raise ValueError(f"{path}: {error}") from error
    content = cleaned.text.encode("utf-8") if cleaned.removed_blocks else original
    return CleanupDocument(path, role, original, content, cleaned.removed_blocks)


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
