"""Plan patch spans in the original text, including mixed CRLF, CR and LF."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from .model import Node, location

BREAKS = re.compile(r"\r\n|\r|\n")


def _block_suffix(body: str) -> str:
    first = BREAKS.search(body)
    header = body[: first.start()] if first else body
    sep = re.search(r"[ \t]+#", header)
    comment = header[sep.start() :] if sep else ""
    # An all-blank scalar owns the header break and all indentation.
    # Only the last physical terminator separates it from the next node.
    content = body[len(header) :].rstrip(" \t\r\n")
    if content:
        trailing = BREAKS.search(body, len(header) + len(content))
    else:
        trailing = re.search(r"(?:\r\n?|\n)\Z", body)
    suffix = body[trailing.start() :] if trailing else ""
    return comment + suffix.replace(" ", "").replace("\t", "")


def inline_trivia(raw: str, node: Node, start: int, end: int) -> tuple[int, int, str, str]:
    header = tail = ""
    if node.style in ("|", ">"):
        suffix = _block_suffix(raw[start:end])
        header = suffix.rstrip("\r\n")
        tail = suffix[len(header) :]
    else:
        # Inline atoms end before their comment and physical line break.
        stop = BREAKS.search(raw, end)
        header = raw[end : stop.start() if stop else len(raw)]
        end += len(header)
    while start and raw[start - 1] in " \t":
        start -= 1
    return start, end, header, tail


@dataclass(frozen=True, slots=True)
class Source:
    raw: str
    text: str

    def offsets(self, positions: Iterable[int]) -> Iterator[int]:
        """Map ordered source offsets to raw text in one pass over CRLF pairs."""
        if len(self.raw) == len(self.text):
            yield from positions
            return
        shift = 0
        pair = self.raw.find("\r\n")
        for position in positions:
            while 0 <= pair < position + shift:
                shift += 1
                pair = self.raw.find("\r\n", pair + 2)
            yield position + shift

    def newline_at(self, start: int) -> str:
        prev = max(self.raw.rfind("\r", 0, start), self.raw.rfind("\n", 0, start))
        if prev >= 0:
            return "\r\n" if self.raw.endswith("\r\n", 0, prev + 1) else self.raw[prev]
        first = BREAKS.search(self.raw)
        return first[0] if first else "\n"

    def span(
        self, node: Node, omitted_in: Node | None, start: int, end: int, token: str
    ) -> tuple[int, int, str]:
        if omitted_in is not None:
            token = (":" if token.startswith(("\r", "\n")) else ": ") + token
            if omitted_in.style != "{}":
                return self._explicit_value(node, omitted_in, start, token)
        elif start == end:
            token = " " + token
        elif node.style in ("|", ">"):
            token += _block_suffix(self.raw[start:end])
        elif self.text[node.end - 1] == "\n":
            end -= 2 if self.raw.endswith("\r\n", 0, end) else 1
        return start, end, token

    def _explicit_value(
        self, node: Node, omitted_in: Node, start: int, token: str
    ) -> tuple[int, int, str]:
        # Explicit block keys take a value indicator on a separate line.
        _, column = location(self.text, omitted_in.start)
        if self.text[node.start - 1] == "\n":
            start -= 2 if self.raw.endswith("\r\n", 0, start) else 1
        line_end = BREAKS.search(self.raw, start)
        start = end = line_end.start() if line_end else len(self.raw)
        newline = line_end or BREAKS.search(self.raw)
        token = (newline[0] if newline else "\n") + " " * (column - 1) + token
        return start, end, token
