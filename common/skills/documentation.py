"""Validate navigation in installed skill documentation."""

from pathlib import Path
import re
import unicodedata


def _slug(text):
    text = re.sub(r"<[^>]*>", "", text).strip().lower()
    return "".join("-" if char.isspace() else char for char in text
                   if char.isspace() or char in "-_" or not unicodedata.category(char).startswith(("P", "S", "C")))


def outline_errors(path: Path):
    lines = path.read_text(encoding="utf-8").splitlines()
    headings = []
    fence = None
    for index, line in enumerate(lines):
        match = re.match(r"^\s*(`{3,}|~{3,})", line)
        if match:
            token = match.group(1)
            if fence is None:
                fence = token[0]
            elif fence == token[0]:
                fence = None
            continue
        if fence is None:
            match = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", line)
            if match:
                headings.append((index, len(match.group(1)), match.group(2)))

    toc = next(((index, level) for index, level, title in headings
                if level == 2 and title.lower() in ("оглавление", "содержание")), None)
    if toc:
        start = toc[0]
        body_start = start + 1
        end = body_start
        while end < len(lines) and (not lines[end].strip() or re.match(r"^\s*(?:[-*+]|\d+[.)])\s+\[", lines[end])):
            end += 1
    else:
        # Some references place the linked list immediately after the title.
        title = next((index for index, level, _ in headings if level == 1), None)
        start = title + 1 if title is not None else 0
        while start < len(lines) and not lines[start].strip():
            start += 1
        end = start
        while end < len(lines) and (not lines[end].strip() or re.match(r"^\s*(?:[-*+]|\d+[.)])\s+\[", lines[end])):
            end += 1
        body_start = start
        if not any(re.search(r"\]\(#[^)]+\)", line) for line in lines[start:end]):
            start = end = body_start = 0

    if len(lines) - (end - start) <= 100:
        return []
    if start == end:
        return ["документ длиннее 100 строк: отсутствует оглавление"]
    errors = []
    boundary = next((index for index, level, title in headings
                     if level == 2 and title.lower() == "граница возможностей"), None)
    if path.name == "SKILL.md" and boundary is not None and start > boundary:
        errors.append("оглавление SKILL.md должно быть перед границей возможностей")
    anchors = re.findall(r"\]\(#([^)]+)\)", "\n".join(lines[body_start:end]))
    if not anchors:
        errors.append("оглавление не содержит ссылок на разделы")
    slugs = set()
    counts = {}
    for index, _, title in headings:
        if start <= index < end:
            continue
        base = _slug(title)
        count = counts.get(base, 0)
        counts[base] = count + 1
        slugs.add(base if count == 0 else f"{base}-{count}")
    for anchor in anchors:
        if anchor not in slugs:
            errors.append(f"ссылка оглавления не найдена: #{anchor}")
    return errors
