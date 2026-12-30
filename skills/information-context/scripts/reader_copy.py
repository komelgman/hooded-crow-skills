"""Build a reader copy and check the files that will actually be handed over."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from context_links import HtmlLinks, INTERNAL, markdown_links, metadata_strings, verify_target
from context_markup import agent_regions, removable_end
from context_support import absolute, input_path, is_link, under
from document_metadata import document_properties, frontmatter_end


def reader_bytes(doc) -> bytes:
    """Only collapse an extra blank separator owned by a removed region."""
    original = doc.original.decode("utf-8")
    bom = "\ufeff" if original.startswith("\ufeff") else ""
    lines = original[len(bom):].splitlines(keepends=True)
    for region in reversed(agent_regions(original)):
        del lines[region.start:removable_end(lines, region)]
    end = frontmatter_end(lines)
    if not end:
        return (bom + "".join(lines)).encode("utf-8")
    raw = "".join(lines)
    fields = document_properties(raw)
    private = {"document-role", "context-layer"}.intersection(fields)
    if "context-layer" in private and "domains" in fields:
        private.add("domains")
    if any(str(key).startswith("context-") and key not in private for key in fields):
        raise ValueError("Unexpected internal metadata in result")
    # Keep authored YAML byte-for-byte. Never reserialize it or remove a
    # continuation line belonging to a different property.
    if private:
        import yaml
        fm = "".join(lines[1:end - 1])
        tree = yaml.compose(fm, Loader=yaml.SafeLoader)
        if tree.flow_style:
            raise ValueError("Review inline YAML properties before delivery")
        remove = set()
        for key, value in tree.value:
            if key.value not in private:
                continue
            if (key.start_mark.line != value.end_mark.line or
                    value.start_mark.line != key.start_mark.line or
                    lines[1 + key.start_mark.line][value.end_mark.column:].strip()):
                raise ValueError("Review comments, aliases or multiline service fields before delivery")
            remove.add(key.start_mark.line + 1)
        if len(remove) != len(private):
            raise ValueError("Cannot safely isolate service fields in YAML")
        remaining = [line for n, line in enumerate(lines) if n not in remove]
        if not any(line.strip() for line in remaining[1:end - len(remove) - 1]):
            remaining = lines[end:]
            if remaining and not remaining[0].strip():
                remaining = remaining[1:]
        lines = remaining
        if document_properties("".join(lines)) != {k: v for k, v in fields.items() if k not in private}:
            raise ValueError("Reader metadata changed unexpectedly")
    return (bom + "".join(lines)).encode("utf-8")


def collect_assets(base, assets, views):
    paths = {}
    excluded = [absolute(v) for v in views or ()]
    for item in assets or ():
        path = absolute(item)
        if (not path.is_relative_to(base) or under(path, excluded) or ".git" in path.parts
                or path.suffix.casefold() in (".md", ".markdown")):
            raise ValueError("Asset must be a selected non-Markdown file under the source root, outside views")
        real = input_path(item)
        if path != real or not real.is_file():
            raise ValueError("Invalid asset path")
        paths[real.relative_to(base)] = real.read_bytes()
    return paths


def content_links(raw, visible):
    links = markdown_links(raw, delivery=True, visible=visible)
    properties = document_properties(raw)
    lines = raw.splitlines(keepends=True)
    last = frontmatter_end(lines)
    if last:
        import yaml
        yaml_text = "".join(lines[1:last - 1])
        try:
            # An inline '#' inside a quoted YAML value is ordinary content.
            gaps, offset = [], 0
            for token in yaml.scan(yaml_text):
                gaps.append(yaml_text[offset:token.start_mark.index])
                offset = token.end_mark.index
            if any("#" in part for part in gaps):
                raise ValueError("Review YAML comments before delivery")
        except yaml.YAMLError as exc:
            raise ValueError("Invalid reader metadata") from exc
    for value in metadata_strings(properties):
        if INTERNAL.search(value):
            raise ValueError("Internal marker in reader metadata")
        if re.search(r"(?i)(?:^|[\s(<])(?:file:|codex:|thread:|/|[a-z]:[\\/])", value):
            raise ValueError("Possible private address in reader metadata")
        if "](" in value or "[[" in value:
            links += markdown_links(value, delivery=True)
        elif re.fullmatch(r"[^\n]+\.(?:png|jpe?g|gif|webp|svg|pdf|md|markdown|html?)(?:[#?].*)?", value, re.I):
            links.append(value)
    return links


def review_copy(files, docs, base, required):
    """The lookup set is the output manifest, never the source filesystem."""
    errors, external, unchecked = [], set(), []
    links_checked = 0
    relative = {base / path: data for path, data in files.items()}
    texts = {base / path: files[path].decode("utf-8-sig") for path in docs}
    if not docs:
        errors.append("No reader document selected")
    visible = []
    for name in files:
        owner = base / name
        try:
            if name in docs:
                links = content_links(texts[owner], visible)
            elif name.suffix.lower() in (".html", ".htm", ".svg"):
                html = HtmlLinks()
                html.feed(files[name].decode("utf-8-sig"))
                html.close()
                if html.unknown:
                    raise ValueError("Review active or unsupported asset dependencies")
                links = html.links
                unchecked.append(str(name))
            else:
                if name.suffix.lower() == ".java":
                    from java_markers import inspect
                    if inspect(files[name])[1]:
                        raise ValueError("Remove temporary Java comments before attaching source")
                elif (name.suffix.lower() in (".json", ".txt", ".xml", ".csv", ".yaml", ".yml")
                      and INTERNAL.search(files[name].decode("utf-8-sig"))):
                    raise ValueError("Review possible internal material in the attachment")
                unchecked.append(str(name))
                continue
            for ref in links:
                try:
                    parsed = urlsplit(ref)
                    if parsed.scheme.casefold() in ("https", "http", "mailto"):
                        if parsed.username or parsed.password or (parsed.scheme != "mailto" and not parsed.hostname):
                            raise ValueError("Invalid or credential-bearing external address")
                        external.add(ref)
                        continue
                    if not ref or parsed.scheme or parsed.netloc or re.match(r"^(?:/|\\|%2f|%5c)", ref, re.I):
                        raise ValueError("Nonportable or unsupported reference")
                    verify_target(owner, ref, relative, texts.__getitem__)
                    links_checked += 1
                except (KeyError, ValueError) as error:
                    errors.append(f"{name}: {error}")
        except (ValueError, UnicodeError) as error:
            errors.append(f"{name}: {error}")
    for term in required or ():
        if not term.strip() or not any(term in passage for passage in visible):
            errors.append("Required reader text missing")
    info = {"state": "blocked" if errors else "preview", "local_links_checked": links_checked,
            "external_links_unverified": len(external), "assets_to_review": unchecked,
            "content_review": "required"}
    return info, errors


def verify_files(root, files, *, single=False):
    """Check all output bytes, including authorized attachments, after publication."""
    root = input_path(root)
    if not single:
        tree = list(root.rglob("*"))
        if any(is_link(p) for p in tree):
            raise ValueError("Link found in published copy")
        actual = {p.relative_to(root) for p in tree if not p.is_dir()}
        if set(files) != actual:
            raise ValueError("The published file set changed")
    for name, data in files.items():
        path = input_path(root / name)
        if path.read_bytes() != data:
            raise ValueError(f"{name}: published content changed")
