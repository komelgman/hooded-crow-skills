"""Parse document references, keeping discovery separate from exact target validation."""
from __future__ import annotations

from collections import defaultdict
import os
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from context_markup import headings
from context_support import absolute, input_path, under
from document_metadata import document_properties, frontmatter_end


INTERNAL = re.compile(
    r"\[!agent-|\btask-context\b|(?<!\w)(?:file:|codex:|thread:|/(?:Users|home|private|tmp)/|[A-Za-z]:[\\/])",
    re.I,
)


class HtmlLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.unknown = False

    def handle_starttag(self, tag, attrs):
        if tag in {"base", "style", "script", "iframe", "embed", "object", "form", "meta", "link"}:
            self.unknown = True
        for key, value in attrs:
            if key in {"href", "src", "poster", "action", "xlink:href"} and value:
                self.links.append(value)
            if (key in {"srcset", "style", "srcdoc", "hidden"} or key.startswith("on")
                    or (value and INTERNAL.search(value))):
                self.unknown = True

    def handle_comment(self, data):
        self.unknown = True

    def handle_data(self, data):
        if INTERNAL.search(data):
            self.unknown = True


def markdown_links(text: str, *, delivery=False, visible=None):
    """Return syntactic links without opening them. Literal examples are opaque."""
    try:
        from markdown_it import MarkdownIt
    except ImportError as exc:
        raise ValueError("Install the skill requirements for Markdown reference checks") from exc
    lines = text.lstrip("\ufeff").splitlines(keepends=True)
    env = {}
    parser = MarkdownIt("commonmark", {"html": True}).enable("table")
    # Include file: and non-HTTP destinations for validation. Never render this input.
    parser.validateLink = lambda url: True
    tokens = parser.parse("".join(lines[frontmatter_end(lines):]), env)
    if visible is not None:
        for block in tokens:
            if block.type == "inline" and block.children:
                # Match reader prose across emphasis, never across paragraphs,
                # raw HTML, link destinations, metadata or literal examples.
                visible.append("".join(
                    part.content if part.type == "text" or (part.type == "code_inline" and delivery) else
                    " " if part.type in {"softbreak", "hardbreak"} else
                    "\n" if part.type in {"html_inline", "image"} else ""
                    for part in block.children))
    pending = list(reversed(tokens))
    html = HtmlLinks()
    links = []
    while pending:
        token = pending.pop()
        if token.children:
            pending.extend(reversed(token.children))
        if token.type in {"link_open", "image"}:
            links.append(token.attrGet("href" if token.type == "link_open" else "src") or "")
        elif token.type in {"html_inline", "html_block"}:
            html.feed(token.content)
            if delivery and "<!--" in token.content:
                raise ValueError("HTML comment needs review before delivery")
        elif token.type == "text":
            links.extend(m.group(1).partition("|")[0] for m in re.finditer(r"\[\[([^\]\n]+)\]\]", token.content))
            if delivery and INTERNAL.search(token.content):
                raise ValueError("Possible internal reference in reader text")
        elif delivery and token.type == "fence" and token.info.strip().casefold() == "task-context":
            raise ValueError("Legacy task-context record remains outside a removable block")
    html.close()
    if delivery and html.unknown:
        raise ValueError("Unsupported HTML dependency or active content needs review")
    links.extend(html.links)
    links.extend(r["href"] for r in env.get("references", {}).values())
    return list(dict.fromkeys(links))


def metadata_strings(value):
    """Walk even nested properties without recursing into a YAML alias cycle."""
    todo, seen = [value], set()
    while todo:
        item = todo.pop()
        if isinstance(item, str):
            yield item
        elif id(item) not in seen and isinstance(item, (dict, list)):
            seen.add(id(item))
            todo.extend(item.values() if isinstance(item, dict) else item)


def local_target(owner: Path, ref: str):
    """Map a local URL or a document-relative path, without following a symlink."""
    if not ref.strip() or "\x00" in ref:
        raise ValueError("Empty or invalid local reference")
    parsed = urlsplit(ref.strip())
    if parsed.scheme and parsed.scheme.lower() != "file" and not re.match(r"^[A-Za-z]:[\\/]", ref):
        return None
    if parsed.netloc:
        raise ValueError("Network file reference is outside the local scope")
    raw = ref.split("#", 1)[0] if re.match(r"^[A-Za-z]:[\\/]", ref) else parsed.path
    path = unquote(raw, errors="strict").replace("\\", "/")
    if os.name == "nt" and parsed.scheme.lower() == "file" and re.match(r"^/[A-Za-z]:/", path):
        path = path[1:]
    if "\x00" in path:
        raise ValueError("Invalid local reference")
    return (absolute(owner.parent / path) if path else owner, unquote(parsed.fragment, errors="strict"))


def require_anchor(text: str, fragment: str):
    if not fragment:
        return
    entries = headings(text)
    candidates = [e for e in entries if fragment == e["anchor"] or fragment == e["title"]]
    if not candidates:
        raise ValueError("Missing or unsupported heading anchor")
    title = candidates[0]["title"].casefold()
    if len(candidates) != 1 or sum(e["title"].casefold() == title for e in entries) != 1:
        raise ValueError("Ambiguous heading anchor")


def verify_target(owner: Path, ref: str, allowed, read):
    resolved = local_target(owner, ref)
    if resolved is None:
        return None
    target, fragment = resolved
    if target not in allowed:
        raise ValueError("Missing or unselected local target")
    if fragment:
        if target.suffix.lower() not in (".md", ".markdown"):
            raise ValueError("Unsupported fragment outside Markdown")
        require_anchor(read(target), fragment)
    return resolved


def view_conflicts(path, text, records, views, *, known=None, uncertain=None):
    """Classify addresses by externally supplied roles, without opening their targets."""
    if not views and uncertain is None:
        return []
    passages = []
    references = set(markdown_links(text, visible=passages))
    metadata = document_properties(text)
    for value in metadata_strings([metadata, *records]):
        references.add(value)
        if "](" in value or "[[" in value or re.search(r"<(?:a|img|object|video)\b", value, re.I):
            references.update(markdown_links(value))
    # Only actual links, properties and path-like references justify an unknown-role
    # warning. Bare words can still expose a known view by its exact filename.
    addresses = references.copy()
    for passage in passages:
        for word in passage.split():
            word = word.strip("()[]<>\"',;").rstrip(".")
            if re.search(r"(?<!\.)\.[a-z][a-z0-9]{0,11}(?:[?#].*)?$", word, re.I):
                references.add(word)
                if "/" in word or "\\" in word:
                    addresses.add(word)
    issues = []
    for ref in sorted(references):
        try:
            location = local_target(path, ref)
        except ValueError:
            # Free-form text may be neither an address nor a valid URL.
            continue
        if location and under(location[0], views):
            issues.append(f"{path}: link from source to a derived view")
        elif (location and ref in addresses and uncertain is not None and location[0] not in known
              and re.fullmatch(r"\.[a-z][a-z0-9]{0,11}", location[0].suffix, re.I)):
            uncertain.add(location[0])
    return issues


class Audit:
    """Check record targets in the selected files and disallow links back to declared views."""

    def __init__(self, scope, evidence=()):
        self.allowed = set(scope.paths)
        self.views = scope.views
        self.unknown = set()
        self.known = self.allowed | {absolute(p) for p in evidence or ()}
        if any(under(p, self.views) for p in self.known):
            raise ValueError("A declared view cannot also serve as evidence")
        self.bindings = 0
        self.sources = defaultdict(set)

    def __call__(self, path, text, records):
        errors = view_conflicts(path, text, records, self.views, known=self.known, uncertain=self.unknown)
        for item in records:
            for src in item["provenance"]:
                ref = src["ref"]
                if src["kind"] in {"code", "document", "observation"}:
                    try:
                        ref = local_target(path, ref) or ref
                    except ValueError:
                        pass
                origin = (src["kind"], ref, src["revision"])
                self.sources[origin].add(item["id"])
            for ref in item["applies_to"]:
                try:
                    if ref.startswith(("task:", "urn:")) or ("://" in ref and not ref.lower().startswith("file:")):
                        continue
                    check = verify_target(path, ref, self.allowed,
                                          lambda p: text if p == path else input_path(p).read_text(encoding="utf-8"))
                    if check is None:
                        raise ValueError("Unsupported target format")
                    self.bindings += 1
                except (OSError, ValueError) as exc:
                    errors.append(f"{path}:{item['line']}: {item['id']}: {exc}")
        return errors

    def result(self):
        return {"local_bindings_checked": self.bindings, "unknown_local_roles": len(self.unknown),
                "same_source_candidates": [sorted(ids) for ids in self.sources.values() if len(ids) > 1],
                "view_roles": "explicit" if self.views else "not-supplied"}
