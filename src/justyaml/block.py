"""Indentation and chomping of literal and folded block scalars."""

from __future__ import annotations

import re

from .model import Node
from .scanner import SPACE, Scanner

HEADER = re.compile(r"([|>])([1-9][+-]?|[+-][1-9]?)?(?:[ \t]+(?:#.*)?)?")


def join_lines(lines: list[str], folded: bool, final_break: bool, chomp: str) -> str:
    result = []
    previous = -1
    for index, line in enumerate(lines):
        if not line:
            continue
        gap = index - previous
        if previous < 0:
            result.append("\n" * index)
        elif folded and line[0] not in SPACE and lines[previous][0] not in SPACE:
            result.append(" " if gap == 1 else "\n" * (gap - 1))
        else:
            result.append("\n" * gap)
        result.append(line)
        previous = index
    breaks = len(lines) - previous - 1 + int(final_break) - int(previous < 0)
    return "".join(result) + _trailing(breaks, chomp, previous >= 0)


def _trailing(breaks: int, chomp: str, content: bool) -> str:
    if "+" in chomp:
        return "\n" * breaks
    return "\n" if "-" not in chomp and content and breaks else ""


def _after_line(scan: Scanner, end: int) -> None:
    if end < scan.length:
        scan.next_line(end)
    else:
        scan.i = end


def _implicit_indent(scan: Scanner, parent: int, lead: int, spaces: int) -> int:
    if spaces > parent and lead > spaces:
        scan.error("Over-indented leading blank line")
    return max(parent + 1, spaces)


def _body(scan: Scanner, parent: int, indent: int | None) -> tuple[list[str], bool]:
    """Detect implicit indentation and consume only the lines owned by this scalar."""
    lines = []
    lead = 0
    final_break = False
    while not scan.boundary():
        end = scan.line_end()
        raw = scan.text[scan.i : end]
        spaces = len(raw) - len(raw.lstrip(" "))
        if spaces < len(raw):
            if indent is None:
                indent = _implicit_indent(scan, parent, lead, spaces)
            if spaces < indent:
                if raw[spaces] == "\t":
                    scan.error("Tab in block scalar indentation")
                break
        else:
            lead = max(lead, spaces)
        lines.append(raw[indent:] if indent is not None else "")
        final_break = end < len(scan.text) or spaces == len(raw)
        _after_line(scan, end)
    return lines, final_break


def block_scalar(scan: Scanner, parent: int) -> Node:
    start = scan.i
    end = scan.line_end()
    match = HEADER.fullmatch(scan.text, start, end)
    if not match:
        scan.error("Invalid block scalar header")
    style, flags = match.groups("")
    _after_line(scan, end)
    digit = flags.strip("+-")
    indent = max(0, parent) + int(digit) if digit else None
    lines, final_break = _body(scan, parent, indent)
    value = join_lines(lines, style == ">", final_break, flags)
    node = Node("scalar", start, scan.i, value, style)
    scan.trivia()
    return node
