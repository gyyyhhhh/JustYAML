"""Structural edits, reference-graph validation and block placement."""

from __future__ import annotations

import math
from collections.abc import Callable, Hashable
from dataclasses import replace
from typing import cast

from . import layout, serialize
from .model import DuplicateKeyError, LimitError, Node, YAMLError
from .resolver import Scalar, Value
from .serialize import Style
from .snapshot import lookup_key
from .source import Source, inline_trivia

_Collection = list[Value] | dict[Hashable, Value]


def canonical(key: Hashable) -> Hashable:
    # Resolver always uses math.nan, which also permits normal dict lookup.
    return math.nan if isinstance(key, float) and math.isnan(key) else key


def substitute(root: Node, target: Node, changed: Node) -> Node:
    if root is target:
        return changed
    if not root.children or target.start < root.start or target.end > root.end:
        return root
    return replace(root, children=tuple(substitute(n, target, changed) for n in root.children))


def parent(expected: Value, path: tuple[Hashable, ...]) -> _Collection:
    # The syntax walk already verified each collection and key.
    for step in path[:-1]:
        if isinstance(expected, list):
            expected = expected[cast(int, step)]
        else:
            expected = cast(dict[Hashable, Value], expected)[canonical(step)]
    return cast(_Collection, expected)


def check_edit_value(value: Value) -> None:
    """Only call after the writer has bounded recursion and expansion."""
    if isinstance(value, (tuple, frozenset)):
        raise TypeError("Stream values must use lists and mappings")
    if isinstance(value, (list, dict)):
        for child in value if isinstance(value, list) else value.values():
            check_edit_value(child)


def remove_entry(parent: _Collection, key: Hashable, node: Node) -> int:
    if isinstance(parent, list):
        if type(key) is not int:
            raise TypeError("A sequence index must be an integer")
        del parent[key]
        return key % len(node.children)
    # The validated mapping is in source order. Match dictionary semantics
    # even for a NaN key, which is unequal to itself.
    for index, item in enumerate(parent):
        if lookup_key(item) == lookup_key(key) and node.children[2 * index].kind == "scalar":
            del parent[key]
            return index
    raise KeyError(key)


def protect_aliases(root: Node, removed_nodes: tuple[Node, ...], text: str) -> None:
    """Reject dangling aliases, including silent rebinding to an older equal anchor."""
    if "&" not in text or "*" not in text:
        return
    targets = {id(n) for n in removed_nodes}
    removed: set[str] = set()

    def visit(node: Node, deleting: bool) -> None:
        deleting = deleting or id(node) in targets
        if node.anchor:
            update = removed.add if deleting else removed.discard
            update(node.anchor)
        if not deleting and node.kind == "alias" and node.value in removed:
            raise YAMLError("Removing this anchor would change other values", text, node.start)
        for child in node.children:
            visit(child, deleting)

    visit(root, False)


def same(left: Value, right: Value) -> bool:
    """Check types too. Python normally considers True, 1 and 1.0 equal."""
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(same(a, b) for a, b in zip(left, right))
    if isinstance(left, dict) and isinstance(right, dict):
        return _same_mapping(left, right)
    if isinstance(left, float) and isinstance(right, float):
        return left.hex() == right.hex()
    return type(left) is type(right) and left == right


def _same_mapping(left: dict[Hashable, Value], right: dict[Hashable, Value]) -> bool:
    if len(left) != len(right):
        return False
    indexed = {lookup_key(k): value for k, value in right.items()}
    for key, value in left.items():
        typed = lookup_key(key)
        if typed not in indexed or not same(value, indexed.pop(typed)):
            return False
    return True


class Tokens:
    def __init__(self, source: Source, encode: Callable[[Scalar, str], str], limit: int) -> None:
        self.source = source
        self.text = source.text
        self.encode = encode
        self.limit = limit

    def token(self, value: Value, column: int = 0, style: Style = "flow", step: int = 2) -> str:
        if column > self.limit:
            raise LimitError("Output size limit exceeded")
        token = serialize.dump(
            value, lambda v: self.encode(v, ""), self.limit, style, step, False, column=column
        )
        check_edit_value(value)
        return token[:-1]

    def insert(
        self,
        parent: _Collection,
        key: Hashable,
        value: Value,
        node: Node,
        style: Style,
        step: int,
    ) -> tuple[int, str]:
        block = style == "block" and not node.style
        if isinstance(parent, list):
            if type(key) is not int:
                raise TypeError("A sequence index must be an integer")
            if not 0 <= key <= len(parent):
                raise IndexError(key)
            parent.insert(key, value)
            token = (
                self.token(value, layout.column(self.text, node) + 2, "block", step)
                if block
                else self.token(value)
            )
            return key, token
        return self._pair(parent, key, value, node, block, step)

    def _pair(
        self,
        parent: dict[Hashable, Value],
        key: Hashable,
        value: Value,
        node: Node,
        block: bool,
        step: int,
    ) -> tuple[int, str]:
        if key in parent:
            raise DuplicateKeyError("Duplicate mapping key", self.text, node.start)
        if not isinstance(key, (str, bool, int, float, type(None))):
            raise TypeError("A new mapping key must be a scalar")
        parent[key] = value
        if block:
            token = self.token({key: value}, layout.column(self.text, node), "block", step)
        else:
            token = self.encode(key, "") + ": " + self.token(value)
        return len(node.entry_starts), token

    def block_span(
        self,
        node: Node,
        parent: Node | None,
        omitted: Node | None,
        start: int,
        end: int,
        value: Value,
        step: int,
        explicit: bool,
    ) -> tuple[int, int, str]:
        newline = self.source.newline_at(start)
        if omitted:
            column = layout.column(self.text, omitted) + step
            body = self.token(value, column, "block", step)
            token = newline + " " * column + body.replace("\n", newline)
            return self.source.span(node, omitted, start, end, token)
        column, inline = layout.placement(self.text, node, parent, step)
        if explicit and parent and not inline and layout.own_line(self.text, node):
            column = layout.column(self.text, parent) + step
        elif node.indentless and not isinstance(value, list):
            column += step
        token = self.token(value, column, "block", step).replace("\n", newline)
        if not inline:
            start, end, token = self.source.span(node, None, start, end, token)
            # A tab can separate a scalar or flow collection from the dash,
            # but only spaces may indent a new block in the same position.
            left = start
            while left and self.source.raw[left - 1] in " \t":
                left -= 1
            width = start - left + column - layout.column(self.text, node)
            return left, end, " " * (width - int(node.start == node.end)) + token
        # Keep an inline comment on the owning key or marker, above the new body.
        start, end, header, tail = inline_trivia(self.source.raw, node, start, end)
        return start, end, header + newline + " " * column + token + tail
