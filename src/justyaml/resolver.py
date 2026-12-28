"""YAML 1.2 Core resolution without dynamic constructors."""

from __future__ import annotations

import math
import re
from collections.abc import Hashable, Iterable, Iterator
from dataclasses import dataclass
from typing import TypeAlias

from .model import Document, DuplicateKeyError, LimitError, Node, YAMLError
from .scanner import MAX_DEPTH, PREFIX

Scalar: TypeAlias = str | int | bool | float | None
Value: TypeAlias = Scalar | list["Value"] | dict[Hashable, "Value"]
NULL = {"", "~", "null", "Null", "NULL"}
BOOLEANS = {
    "true": True,
    "True": True,
    "TRUE": True,
    "false": False,
    "False": False,
    "FALSE": False,
}
LEGACY = re.compile(r"y|Y|yes|Yes|YES|n|N|no|No|NO|on|On|ON|off|Off|OFF")
DECIMAL = re.compile(r"[-+]?[0-9]+")
OCTAL = re.compile(r"0o[0-7]+")
HEX = re.compile(r"0x[0-9a-fA-F]+")
FLOAT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?")
INFINITY = re.compile(r"[-+]?\.(?:inf|Inf|INF)")
WHOLE = re.compile(r"[+-]?[0-9]+\.0+")
NAN = {".nan", ".NaN", ".NAN"}
CORE_TAGS = {"int", "bool", "float", "str", "null", "map", "seq"}


def scalar(node: Node, text: str) -> Scalar:
    """Resolve a scalar without interpreting names outside the Core schema."""
    s = node.value
    tag = node.tag.removeprefix(PREFIX)
    if node.tag:
        if not node.tag.startswith(PREFIX) or tag not in CORE_TAGS or tag == "str":
            return s
    elif node.style != ":":
        return s
    if tag in ("", "null") and s in NULL:
        return None
    if tag in ("", "bool") and s in BOOLEANS:
        return BOOLEANS[s]
    if tag in ("", "int"):
        base = (
            10
            if DECIMAL.fullmatch(s)
            else 8
            if OCTAL.fullmatch(s)
            else 16
            if HEX.fullmatch(s)
            else 0
        )
        if base:
            if len(s) > 640:
                raise LimitError("Integer digit limit exceeded", text, node.start)
            return int(s, base)
    if tag in ("", "float"):
        if INFINITY.fullmatch(s):
            return -math.inf if s.startswith("-") else math.inf
        if s in NAN:
            return math.nan
        if FLOAT.fullmatch(s):
            return float(s)
    if tag:
        raise YAMLError(f"Invalid !!{tag} scalar", text, node.start)
    return s


def hashable(value: Value) -> Hashable:
    """Convert compound mapping keys to immutable Python equivalents."""
    if isinstance(value, list):
        return tuple(hashable(x) for x in value)
    if isinstance(value, dict):
        return frozenset((k, hashable(v)) for k, v in value.items())
    return value


@dataclass(frozen=True, slots=True)
class Resolved:
    value: Value
    weight: int
    depth: int
    height: int


class Resolver:
    """Count the full logical expansion even when aliases share a Python object."""

    def __init__(
        self,
        text: str,
        strict: bool,
        max_nodes: int,
        max_alias_depth: int,
        preserve_floats: bool = False,
    ) -> None:
        self.text = text
        self.preserve_floats = preserve_floats
        self.strict = strict
        self.remaining = max_nodes
        self.max_alias_depth = max_alias_depth
        self.anchors: dict[str, Resolved | None] = {}

    def charge(self, count: int, node: Node) -> None:
        self.remaining -= count
        if self.remaining < 0:
            raise LimitError("Expanded node limit exceeded", self.text, node.start)

    def resolve(self, node: Node) -> Resolved:
        if node.kind == "alias":
            if node.value not in self.anchors:
                raise YAMLError("Unknown alias", self.text, node.start)
            target = self.anchors[node.value]
            if target is None or target.depth >= self.max_alias_depth:
                raise LimitError("Recursive alias or alias depth exceeded", self.text, node.start)
            self.charge(target.weight, node)
            return Resolved(target.value, target.weight, target.depth + 1, target.height)
        if node.anchor:
            self.anchors[node.anchor] = None
        initial = self.remaining
        self.charge(1, node)
        depth = 0
        height = 0
        value: Value
        if node.kind == "scalar":
            value = scalar(node, self.text)
            # JSON uses one number category. Preserve explicit types and negative zero.
            if (
                not self.preserve_floats
                and isinstance(value, float)
                and not node.tag
                and WHOLE.fullmatch(node.value)
                and abs(value) < 2**53
                and (value or not node.value.startswith("-"))
            ):
                value = int(value)
        else:
            tag = node.tag.removeprefix(PREFIX)
            if node.tag.startswith(PREFIX) and tag in CORE_TAGS and tag != node.kind:
                raise YAMLError("Collection has an incompatible tag", self.text, node.start)
            if node.kind == "seq":
                seq: list[Value] = []
                for child in node.children:
                    item = self.resolve(child)
                    depth = max(depth, item.depth)
                    height = max(height, item.height + 1)
                    seq.append(item.value)
                value = seq
            else:
                mapping: dict[Hashable, Value] = {}
                children = iter(node.children)
                for key_node in children:
                    key = self.resolve(key_node)
                    name = hashable(key.value)
                    if self.strict and name in mapping:
                        raise DuplicateKeyError("Duplicate mapping key", self.text, key_node.start)
                    item = self.resolve(next(children))
                    mapping[name] = item.value
                    depth = max(depth, key.depth, item.depth)
                    height = max(height, key.height + 1, item.height + 1)
                value = mapping
        # The syntax depth of an alias omits its target. Bound the actual
        # collection height before it can be used as a compound key.
        if height > MAX_DEPTH:
            raise LimitError("Expanded collection nesting exceeded", self.text, node.start)
        result = Resolved(value, initial - self.remaining, depth, height)
        # A nested declaration of the same name is later in serialization order.
        if node.anchor and self.anchors[node.anchor] is None:
            self.anchors[node.anchor] = result
        return result


@dataclass(frozen=True, slots=True)
class AuditWarning:
    value: str
    line: int
    column: int
    legacy_boolean: bool


def legacy_scalars(documents: Iterable[Document]) -> Iterator[Node]:
    """Walk syntax in source order. Aliases never repeat the target's span."""

    def visit(node: Node) -> Iterator[Node]:
        if node.style == ":" and not node.tag and LEGACY.fullmatch(node.value):
            yield node
        for child in node.children:
            yield from visit(child)

    for doc in documents:
        yield from visit(doc.root)


def warnings(documents: Iterable[Document], text: str) -> Iterator[AuditWarning]:
    # Count each span once even when many findings share one long line.
    line = 1
    start = previous = 0
    for node in legacy_scalars(documents):
        breaks = text.count("\n", previous, node.start)
        if breaks:
            line += breaks
            start = text.rfind("\n", previous, node.start) + 1
        column = node.start - start + 1 - int(text.startswith("\ufeff", start, node.start))
        yield AuditWarning(node.value, line, column, node.value.lower() in {"on", "yes", "y"})
        previous = node.start
