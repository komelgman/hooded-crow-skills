"""Read document-wide Obsidian properties without rewriting unrelated YAML."""
from __future__ import annotations


def frontmatter_end(lines: list[str]) -> int:
    """Return the first Markdown body line, keeping YAML values opaque."""
    if not lines or lines[0].rstrip("\r\n") != "---":
        return 0
    for index, line in enumerate(lines[1:], 1):
        if line.rstrip("\r\n") in ("---", "..."):
            return index + 1
    raise ValueError("Unclosed YAML frontmatter; close it before processing document content")


CONTEXT_FIELDS = ("id", "type", "status", "summary", "applies-to", "provenance", "supersedes")


def document_properties(text: str) -> dict:
    """Read properties once, rejecting ambiguous role and context metadata."""
    lines = text.lstrip("\ufeff").splitlines(keepends=True)
    prefix = frontmatter_end(lines)
    if not prefix:
        return {}
    frontmatter = "".join(lines[1:prefix - 1])
    try:
        import yaml
    except ImportError as error:
        raise ValueError("PyYAML is required; install the skill's requirements.txt in its Python environment") from error
    try:
        node = yaml.compose(frontmatter, Loader=yaml.SafeLoader)
        if node is not None and not isinstance(node, yaml.MappingNode):
            raise ValueError("YAML frontmatter must be a property mapping")
        if node is not None:
            names = [key.value for key, _ in node.value if isinstance(key, yaml.ScalarNode)]
            for name in ("document-role", *("context-" + field for field in CONTEXT_FIELDS)):
                if names.count(name) > 1:
                    raise ValueError(f"Duplicate {name} property")
            pending = [value for key, value in node.value
                       if isinstance(key, yaml.ScalarNode) and key.value in {"context-" + field for field in CONTEXT_FIELDS}]
            visited = set()
            while pending:
                child = pending.pop()
                if id(child) in visited:
                    continue
                visited.add(id(child))
                if isinstance(child, yaml.MappingNode):
                    keys = [key.value for key, _ in child.value if isinstance(key, yaml.ScalarNode)]
                    if len(keys) != len(set(keys)):
                        raise ValueError("Duplicate key in context metadata")
                    pending.extend(value for _, value in child.value)
                elif isinstance(child, yaml.SequenceNode):
                    pending.extend(child.value)
        metadata = yaml.safe_load(frontmatter) or {}
    except yaml.YAMLError as error:
        raise ValueError(f"Invalid YAML frontmatter: {error}") from error
    return metadata


def document_role(text: str) -> str | None:
    metadata = document_properties(text)
    if "document-role" not in metadata:
        return None
    role = metadata["document-role"]
    if role not in ("context", "result"):
        raise ValueError("document-role must be context or result; remove the property to leave the role unspecified")
    return role
