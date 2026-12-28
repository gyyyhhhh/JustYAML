"""Plan structural edits without re-emitting neighboring nodes or their trivia."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .model import Node

# Between flow entries there can only be whitespace, a separator and comments.
SEPARATORS = re.compile(r"#[^\n]*|,")


@dataclass(frozen=True, slots=True)
class Change:
    """Replace a half-open interval in the parser's LF-normalized coordinate space."""

    start: int
    end: int
    text: str = ""


def _line_start(text: str, offset: int) -> int:
    start = text.rfind("\n", 0, offset) + 1
    return start + int(text.startswith("\ufeff", start))


def column(text: str, node: Node) -> int:
    return node.start - _line_start(text, node.start)


def own_line(text: str, node: Node) -> bool:
    return not text[_line_start(text, node.start) : node.start].strip(" ")


def indent_step(text: str, node: Node, parent: Node | None = None) -> int:
    """Use a real block boundary, ignoring inline values, comments and literal bodies."""
    if parent and own_line(text, node) and column(text, node) > column(text, parent):
        return column(text, node) - column(text, parent)
    container = parent or node
    base = column(text, container)
    for child in container.children:
        if (
            child.children
            and not child.style
            and own_line(text, child)
            and column(text, child) > base
        ):
            return column(text, child) - base
    return 2


def placement(text: str, node: Node, parent: Node | None, step: int) -> tuple[int, bool]:
    """Choose a block column and whether the first token must move down a line."""
    left = _line_start(text, node.start)
    prefix = text[left : node.start].rstrip(" \t")
    if not prefix or (
        parent
        and parent.kind == "seq"
        and not node.anchor
        and not node.tag
        and prefix.endswith("-")
    ):
        # A zero-width item sits at the dash. Its inserted space shifts the
        # first token one column to the right, as on every continuation line.
        return node.start - left + int(node.start == node.end), False
    return (column(text, parent) + step if parent else 0), True


def _after_line(text: str, end: int) -> int:
    # A block scalar's end can already own the physical line break.
    if text[end - 1] == "\n":
        return end
    stop = text.find("\n", end)
    return len(text) if stop < 0 else stop + 1


def _entry_end(node: Node, index: int) -> int:
    stride = 2 if node.kind == "map" else 1
    return node.children[(index + 1) * stride - 1].end


def _ends_in_block(node: Node) -> bool:
    while node.children:
        node = node.children[-1]
    return node.style in ("|", ">")


def _flow_insert(node: Node, index: int, token: str) -> list[Change]:
    starts = node.entry_starts
    if not starts:
        return [Change(node.end - 1, node.end - 1, token)]
    if starts[0] == node.start:
        # A bare pair inside a flow sequence needs braces for a second key.
        return [
            Change(node.start, node.start, "{"),
            Change(node.end, node.end, ", " + token + "}"),
        ]
    if index < len(starts):
        return [Change(starts[index], starts[index], token + ", ")]
    end = node.children[-1].end
    return [Change(end, end, ", " + token)]


def insert(text: str, node: Node, index: int, token: str) -> list[Change]:
    if node.style:
        return _flow_insert(node, index, token)
    starts = node.entry_starts

    indent = " " * column(text, node)
    if node.kind == "seq":
        token = "- " + token
    elif node.end == len(text) and not text.endswith("\n") and _ends_in_block(node):
        # Appending a new line here could add an LF to a literal or folded
        # scalar. A mapping permits the new key immediately before that entry.
        index -= 1
    if index < len(starts):
        return [Change(starts[index], starts[index], token + "\n" + indent)]
    at = _after_line(text, node.end)
    line = indent + token
    return [Change(at, at, line + "\n" if text[at - 1] == "\n" else "\n" + line)]


def _comma(text: str, start: int, end: int) -> int | None:
    return next((m.start() for m in SEPARATORS.finditer(text, start, end) if m[0] == ","), None)


def _flow_remove(text: str, node: Node, index: int) -> list[Change]:
    starts = node.entry_starts
    start, end = starts[index], _entry_end(node, index)
    if starts[0] == node.start:
        return [Change(start, end, "{}")]
    if index > 0 and index + 1 == len(starts):
        # The previous separator belongs to the last entry. Retain any
        # trailing comma and the original spaces on both sides of it.
        previous = _entry_end(node, index - 1)
        comma = _comma(text, previous, start)
        assert comma is not None  # The parser required a separator between entries.
        if not text[comma + 1 : start].strip(" \t"):
            return [Change(comma, end)]
        return [Change(comma, comma + 1), Change(start, end)]
    stop = starts[index + 1] if index + 1 < len(starts) else node.end - 1
    comma = _comma(text, end, stop)
    if comma is None:
        return [Change(start, end)]
    right = comma + 1
    while right < stop and text[right] in " \t":
        right += 1
    return [Change(start, end), Change(comma, right)]


def remove(text: str, node: Node, index: int) -> list[Change]:
    if node.style:
        return _flow_remove(text, node, index)
    starts = node.entry_starts
    start = starts[index]
    end = _entry_end(node, index)
    if len(starts) == 1:
        # Keep a collection a collection, even if the value was a block scalar.
        end -= int(text[end - 1] == "\n")
        token = "{}" if node.kind == "map" else "[]"
        return [Change(start, end, ("  " if node.indentless else "") + token)]

    left, right = _line_start(text, start), _after_line(text, end)
    if text[left:start].strip(" "):
        # Compact collection such as "- a: 1\n  b: 2". Keep the outer dash.
        following = starts[index + 1]
        if not text[right:following].strip(" "):
            return [Change(start, following)]
        return [Change(start, right - 1)]
    if index > 0 and text[right - 1] != "\n" and text[_entry_end(node, index - 1) - 1] != "\n":
        # Last entry in a file with no terminal newline. Never remove a break
        # that contributes to a preceding block scalar's value.
        left -= 1
    return [Change(left, right)]
