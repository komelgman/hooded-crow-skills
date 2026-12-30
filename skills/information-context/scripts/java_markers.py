"""Parse opt-in Java comment pairs. No compilation or execution of the project."""
from __future__ import annotations

from dataclasses import dataclass
import re


PAIR = re.compile(r"// \[ic:(begin|end) ([A-Za-z0-9][A-Za-z0-9_.:-]{0,127})\][ \t]*")
DECLARATIONS = {"class_declaration", "interface_declaration", "record_declaration", "enum_declaration"}
METHODS = {"method_declaration", "constructor_declaration"}


def parse(code):
    try:
        from tree_sitter import Language, Parser
        import tree_sitter_java
    except ImportError as exc:
        raise ValueError("Install requirements-java.txt for Java syntax support") from exc
    code.decode("utf-8")
    if re.search(rb"\\u+", code) or b"\r" in code.replace(b"\r\n", b""):
        raise ValueError("Review Java Unicode escapes or lone CR before editing")
    tree = Parser(Language(tree_sitter_java.language())).parse(code)
    if tree.root_node.has_error:
        raise ValueError("Java syntax is invalid or unsupported by the parser")
    return tree.root_node


def text(node):
    return node.text.decode("utf-8")


def signature(node, package):
    components = []
    parent = node.parent
    while parent is not None:
        if parent.type in DECLARATIONS:
            components.append(text(parent.child_by_field_name("name")))
        elif parent.type in METHODS or parent.type in {"object_creation_expression", "enum_constant"}:
            return None
        parent = parent.parent
    if not components:
        return None
    args = []
    for arg in node.child_by_field_name("parameters").named_children:
        if arg.type in ("line_comment", "block_comment"):
            continue
        if arg.type == "formal_parameter":
            argument_type = text(arg.child_by_field_name("type"))
            dimensions = arg.child_by_field_name("dimensions")
            if dimensions:
                argument_type += text(dimensions)
        elif arg.type == "spread_parameter":
            choices = [n for n in arg.named_children
                       if n.type not in ("variable_declarator", "modifiers", "line_comment", "block_comment")]
            if len(choices) != 1:
                return None
            argument_type = text(choices[0]) + "..."
        else:
            return None
        args.append(re.sub(r"\s+", "", argument_type))
    name = text(node.child_by_field_name("name"))
    return package + ".".join(reversed(components)) + "." + name + "(" + ",".join(args) + ")"


@dataclass(frozen=True)
class Marker:
    key: str
    symbol: str
    body: str
    start: int
    end: int


def line_start(code, node):
    offset = code.rfind(b"\n", 0, node.start_byte) + 1
    if code[offset:node.start_byte].strip():
        raise ValueError("A marker or targeted declaration must start on its own line")
    return offset


def is_documentation(node):
    return ((node.type == "block_comment" and node.text.startswith(b"/**")) or
            (node.type == "line_comment" and node.text.startswith(b"///")))


def next_method(node):
    node = node.next_named_sibling
    while node and is_documentation(node):
        node = node.next_named_sibling
    if not node or node.type not in METHODS:
        raise ValueError("A comment pair must precede one method and its documentation")
    return node


def inspect(code):
    root = parse(code)
    package = ""
    for child in root.named_children:
        if child.type == "package_declaration":
            parts = [n for n in child.named_children if n.type in ("identifier", "scoped_identifier")]
            if len(parts) != 1:
                raise ValueError("Ambiguous Java package")
            package = text(parts[0]) + "."
    pending, methods, markers = [root], {}, []
    active = None
    while pending:
        node = pending.pop()
        pending.extend(reversed(node.named_children))
        if node.type in METHODS:
            name = signature(node, package)
            if name:
                if name in methods:
                    raise ValueError("Ambiguous method signature")
                methods[name] = node
        if node.type not in ("line_comment", "block_comment"):
            continue
        comment = text(node).removesuffix("\r")
        if "[ic:" not in comment.casefold():
            continue
        match = PAIR.fullmatch(comment)
        if not match or node.type != "line_comment":
            raise ValueError(f"Unrecognized or public Java marker at line {node.start_point.row + 1}")
        start = line_start(code, node)
        if match[1] == "begin":
            if active or any(m.key == match[2] for m in markers):
                raise ValueError("Nested or repeated marker")
            active = (node, start, match[2])
            continue
        if not active or match[2] != active[2] or node.parent != active[0].parent:
            raise ValueError("Unpaired markers, different locations or different IDs")
        if active[0].prev_named_sibling and is_documentation(active[0].prev_named_sibling):
            raise ValueError("Move the marker above the complete documentation block")
        body = code[active[0].end_byte:start].splitlines()[1:]
        if not body or any(not re.fullmatch(rb"[ \t]*// [^\r\n]*", line) for line in body):
            raise ValueError("Only ordinary standalone comment lines may appear inside a marker")
        end = code.find(b"\n", node.end_byte)
        if end < 0:
            raise ValueError("No following declaration")
        symbol = signature(next_method(node), package)
        if not symbol:
            raise ValueError("Unsupported or anonymous method target")
        markers.append(Marker(match[2], symbol,
                              "\n".join(line.lstrip()[3:].decode("utf-8") for line in body),
                              active[1], end + 1))
        active = None
    if active:
        raise ValueError("Unclosed Java marker")
    return methods, markers


def clean(code, markers):
    for marker in reversed(markers):
        code = code[:marker.start] + code[marker.end:]
    return code


def insert(code, method, key, summary):
    node = method
    while node.prev_named_sibling and is_documentation(node.prev_named_sibling):
        node = node.prev_named_sibling
    start = line_start(code, node)
    indent = code[start:node.start_byte]
    line_end = b"\r\n" if b"\r\n" in code else b"\n"
    block = [f"[ic:begin {key}]", summary, f"[ic:end {key}]"]
    content = b"".join(indent + b"// " + part.encode("utf-8") + line_end for part in block)
    return code[:start] + content + code[start:]
