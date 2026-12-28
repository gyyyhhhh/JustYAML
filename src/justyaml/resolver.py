"""YAML 1.2 Core resolution without dynamic constructors."""

from __future__ import annotations

import math
import re
from collections.abc import Hashable, Iterable, Iterator
from dataclasses import dataclass
from typing import NamedTuple, TypeAlias

from .model import Document, DuplicateKeyError, LimitError, Node, YAMLError
from .scanner import MAX_DEPTH, PREFIX

Scalar: TypeAlias = str | int | bool | float | None
Value: TypeAlias = Scalar | list["Value"] | dict[Hashable, "Value"]
DEFAULT_MAX_NODES = 100_000
DEFAULT_MAX_ALIAS_DEPTH = 32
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
CORE_START = "+-.0123456789~tTfFnN"
CORE_TAGS = {"int", "bool", "float", "str", "null", "map", "seq"}


def _core_tag(node: Node) -> str:
    tag = node.tag.removeprefix(PREFIX)
    return tag if node.tag.startswith(PREFIX) and tag in CORE_TAGS else "str"


def scalar(node: Node, text: str, *, preserve_floats: bool = True) -> Scalar:
    """Resolve a scalar without interpreting names outside the Core schema."""
    s = node.value
    if not node.tag:
        if node.style != ":" or (s and s[0] not in CORE_START):
            return s
        if s and s[0] in "0123456789" and s.isascii() and s.isdigit() and len(s) <= 640:
            return int(s)
        if s in BOOLEANS:
            return BOOLEANS[s]
    return _resolve_scalar(node, text, preserve_floats)


def _resolve_scalar(node: Node, text: str, preserve_floats: bool) -> Scalar:
    s = node.value
    tag = _core_tag(node) if node.tag else ""
    if tag == "str":
        return s
    if tag in ("", "null") and s in NULL:
        return None
    if tag in ("", "bool") and s in BOOLEANS:
        return BOOLEANS[s]
    if (
        s
        and s[0] in "+-.0123456789"
        and (number := _number(node, text, tag, preserve_floats)) is not None
    ):
        return number
    if tag:
        raise YAMLError(f"Invalid !!{tag} scalar", text, node.start)
    return s


def _number(node: Node, text: str, tag: str, preserve_floats: bool) -> int | float | None:
    """Only plain or numeric-tagged tokens can match a Core numeric production."""
    s = node.value
    if tag in ("", "int"):
        base = _integer_base(s)
        if base:
            if len(s) > 640:
                raise LimitError("Integer digit limit exceeded", text, node.start)
            return int(s, base)
    if tag in ("", "float"):
        return _float(s, tag, preserve_floats)
    return None


def _float(s: str, tag: str, preserve_floats: bool) -> int | float | None:
    if INFINITY.fullmatch(s):
        return -math.inf if s.startswith("-") else math.inf
    if s in NAN:
        return math.nan
    if FLOAT.fullmatch(s):
        value = float(s)
        # Normalize only implicit whole decimals, preserving explicit types and -0.0.
        if (
            not preserve_floats
            and not tag
            and WHOLE.fullmatch(s)
            and abs(value) < 2**53
            and (value or not s.startswith("-"))
        ):
            return int(value)
        return value
    return None


def _integer_base(s: str) -> int:
    if DECIMAL.fullmatch(s):
        return 10
    if OCTAL.fullmatch(s):
        return 8
    if HEX.fullmatch(s):
        return 16
    return 0


def hashable(value: Value) -> Hashable:
    """Convert compound mapping keys to immutable Python equivalents."""
    if isinstance(value, list):
        return tuple(hashable(x) for x in value)
    if isinstance(value, dict):
        return frozenset((k, hashable(v)) for k, v in value.items())
    return value


class Resolved(NamedTuple):
    value: Value
    weight: int
    depth: int
    height: int


class Resolver:
    """Count the full logical expansion even when aliases share a Python object."""

    def __init__(
        self,
        text: str,
        strict: bool = True,
        max_nodes: int = DEFAULT_MAX_NODES,
        max_alias_depth: int = DEFAULT_MAX_ALIAS_DEPTH,
        preserve_floats: bool = False,
    ) -> None:
        self.text = text
        self.preserve_floats = preserve_floats
        self.strict = strict
        self.remaining = max_nodes
        self.max_alias_depth = max_alias_depth
        self.anchors: dict[str, Resolved | None] = {}

    def document(self, doc: Document) -> Value:
        """Reset document-local anchors while retaining the stream's expansion budget."""
        self.anchors.clear()
        return self.resolve(doc.root).value

    def validated(self, documents: Iterable[Document]) -> Iterator[Document]:
        """Check each document before requesting the next one from the parser."""
        for doc in documents:
            self.document(doc)
            yield doc

    def charge(self, count: int, node: Node) -> None:
        self.remaining -= count
        if self.remaining < 0:
            raise LimitError("Expanded node limit exceeded", self.text, node.start)

    def resolve(self, node: Node) -> Resolved:
        if node.kind == "alias":
            return self._alias(node)
        if node.anchor:
            self.anchors[node.anchor] = None
        self.charge(1, node)
        if node.kind == "scalar":
            value = scalar(node, self.text, preserve_floats=self.preserve_floats)
            result = Resolved(value, 1, 0, 0)
        else:
            result = self._collection(node)
        # A nested declaration of the same name is later in serialization order.
        if node.anchor and self.anchors[node.anchor] is None:
            self.anchors[node.anchor] = result
        return result

    def _alias(self, node: Node) -> Resolved:
        if node.value not in self.anchors:
            raise YAMLError("Unknown alias", self.text, node.start)
        target = self.anchors[node.value]
        if target is None or target.depth >= self.max_alias_depth:
            raise LimitError("Recursive alias or alias depth exceeded", self.text, node.start)
        self.charge(target.weight, node)
        return Resolved(target.value, target.weight, target.depth + 1, target.height)

    def _collection(self, node: Node) -> Resolved:
        if (
            node.tag
            and node.tag.startswith(PREFIX)
            and (tag := node.tag.removeprefix(PREFIX)) in CORE_TAGS
            and tag != node.kind
        ):
            raise YAMLError("Collection has an incompatible tag", self.text, node.start)
        before_children = self.remaining
        if node.kind == "seq":
            value, depth, height = self._sequence(node)
        else:
            value, depth, height = self._mapping(node)
        # The syntax depth of an alias omits its target. Bound the actual
        # collection height before it can be used as a compound key.
        if height > MAX_DEPTH:
            raise LimitError("Expanded collection nesting exceeded", self.text, node.start)
        return Resolved(value, 1 + before_children - self.remaining, depth, height)

    def _sequence(self, node: Node) -> tuple[Value, int, int]:
        depth = 0
        height = int(bool(node.children))
        seq: list[Value] = []
        for child in node.children:
            if child.kind == "scalar" and not child.anchor and self.remaining > 0:
                self.remaining -= 1
                seq.append(scalar(child, self.text, preserve_floats=self.preserve_floats))
            else:
                item = self.resolve(child)
                depth = max(depth, item.depth)
                height = max(height, item.height + 1)
                seq.append(item.value)
        return seq, depth, height

    def _mapping(self, node: Node) -> tuple[Value, int, int]:
        depth = 0
        height = int(bool(node.children))
        mapping: dict[Hashable, Value] = {}
        children = iter(node.children)
        for key in children:
            name: Hashable
            if key.kind == "scalar" and not key.anchor and self.remaining > 0:
                self.remaining -= 1
                name = (
                    key.value
                    if not key.tag and key.value and key.value[0] not in CORE_START
                    else scalar(key, self.text, preserve_floats=self.preserve_floats)
                )
            else:
                resolved = self.resolve(key)
                name = hashable(resolved.value)
                depth = max(depth, resolved.depth)
                height = max(height, resolved.height + 1)
            if self.strict and name in mapping:
                raise DuplicateKeyError("Duplicate mapping key", self.text, key.start)
            child = next(children)
            if child.kind == "scalar" and not child.anchor and self.remaining > 0:
                self.remaining -= 1
                mapping[name] = scalar(child, self.text, preserve_floats=self.preserve_floats)
            else:
                item = self.resolve(child)
                mapping[name] = item.value
                depth = max(depth, item.depth)
                height = max(height, item.height + 1)
        return mapping, depth, height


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
