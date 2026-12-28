"""Lexical operations shared by the flow and indentation grammars."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import NoReturn
from urllib.parse import unquote

from .model import LimitError, Node, YAMLError

SPACE = " \t"
BREAK = " \t\n\0"
FLOW = "[]{},"
PREFIX = "tag:yaml.org,2002:"
ESCAPES = dict(zip('0abtnvfre "\\/N_LP\t', '\0\a\b\t\n\v\f\r\x1b "\\/\x85\xa0\u2028\u2029\t'))
INVALID = re.compile(r"[^\t\n\x20-\x7e\x85\xa0-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
ANCHOR = re.compile(r"[^ \t\n\[\]{},]+")
HEX = re.compile(r"[0-9A-Fa-f]+")
BAD_PERCENT = re.compile(r"%(?![0-9a-fA-F]{2})")
PLAIN_STOP = re.compile(r"\n|:(?=[ \t\n]|$)|(?<=[ \t])#")
FLOW_STOP = re.compile(r"[\n\[\]{},]|:(?=[ \t\n\[\]{},]|$)|(?<=[ \t])#")
QUOTED_STOP = {"'": re.compile(r"['\n]"), '"': re.compile(r'["\\\n]')}
SEPARATION = re.compile(r"[ \t\n]+")
MAX_DEPTH = 100
MAX_SIZE = 16 * 1024 * 1024


def encoding(data: bytes) -> str:
    """Use the ordered signatures from YAML 1.2.2 §5.2, keeping any BOM in the text."""
    if data.startswith((b"\x00\x00\xfe\xff", b"\x00\x00\x00")):
        return "utf-32-be"
    if data.startswith(b"\xff\xfe\x00\x00") or data[1:4] == b"\0\0\0":
        return "utf-32-le"
    if data.startswith((b"\xfe\xff", b"\0")):
        return "utf-16-be"
    if data.startswith(b"\xff\xfe") or data[1:2] == b"\0":
        return "utf-16-le"
    return "utf-8"


def decode(data: str | bytes) -> str:
    if len(data) > MAX_SIZE:
        raise LimitError("Input size limit exceeded")
    if isinstance(data, bytes):
        codec = encoding(data)
        try:
            return data.decode(codec)
        except UnicodeDecodeError as exc:
            raise YAMLError(f"Invalid {codec} input at byte {exc.start}") from exc
    return data


@dataclass(slots=True)
class Properties:
    anchor: str = ""
    tag: str = ""

    def any(self) -> bool:
        return bool(self.anchor or self.tag)


class Scanner:
    def __init__(self, source: str) -> None:
        self.text = source.replace("\r\n", "\n").replace("\r", "\n")
        bad = INVALID.search(self.text)
        if bad:
            raise YAMLError("Non-printable character", self.text, bad.start())
        self.i = int(self.text.startswith("\ufeff"))
        self.tags: dict[str, str] = {}
        self.length = len(self.text)
        self.remaining = 200_000

    def error(self, reason: str) -> NoReturn:
        raise YAMLError(reason, self.text, self.i)

    def count(self, depth: int) -> None:
        self.remaining -= 1
        if depth > MAX_DEPTH or self.remaining < 0:
            raise LimitError("Syntax tree limit exceeded", self.text, self.i)

    def peek(self, delta: int = 0) -> str:
        pos = self.i + delta
        return self.text[pos] if pos < self.length else "\0"

    def line_start(self) -> int:
        start = self.text.rfind("\n", 0, self.i) + 1
        return start + int(self.text.startswith("\ufeff", start))

    def column(self) -> int:
        return self.i - self.line_start()

    def line_end(self) -> int:
        end = self.text.find("\n", self.i)
        return len(self.text) if end < 0 else end

    def marker(self, token: str) -> bool:
        return self.text.startswith(token, self.i) and self.column() == 0 and self.peek(3) in BREAK

    def boundary(self) -> bool:
        return self.peek() == "\0" or self.marker("---") or self.marker("...")

    def indicator(self, c: str, flow: bool = False) -> bool:
        return (
            self.i < self.length
            and self.text[self.i] == c
            and self.peek(1) in (BREAK + FLOW if flow else BREAK)
        )

    def spaces(self) -> None:
        text, pos = self.text, self.i
        while pos < self.length and text[pos] in SPACE:
            pos += 1
        self.i = pos

    def trivia(self) -> None:
        """Consume separation spaces, blank lines and comments."""
        while self.i < self.length:
            gap = SEPARATION.match(self.text, self.i)
            if gap:
                self.i = gap.end()
            if self.i == self.length or self.text[self.i] != "#":
                return
            self.i = self.line_end()

    def end_line(self) -> None:
        """Consume trailing content after a validated document-end marker."""
        self.spaces()
        if self.peek() not in "\0\n#":
            self.error("Unexpected trailing content")
        self.trivia()

    def indented(self, parent: int) -> bool:
        return self.text.startswith(" " * (parent + 1), self.line_start())

    def name(self) -> str:
        self.i += 1
        match = ANCHOR.match(self.text, self.i)
        if not match:
            self.error("Missing anchor name")
        self.i = match.end()
        return match.group()

    def uri(self, value: str) -> str:
        if BAD_PERCENT.search(value):
            self.error("Invalid percent escape in tag")
        try:
            return unquote(value, errors="strict")
        except UnicodeDecodeError:
            self.error("Invalid UTF-8 in tag")

    def tag(self) -> str:
        start = self.i
        self.i += 1
        if self.peek() == "<":
            self.i += 1
            stop = self.text.find(">", self.i, self.line_end())
            value = self.text[self.i : stop]
            if stop < 0 or not value or any(c in SPACE for c in value):
                self.error("Invalid verbatim tag")
            self.i = stop + 1
            return self.uri(value)
        while self.peek() not in BREAK + FLOW:
            self.i += 1
        name = self.text[start : self.i]
        if name == "!":
            return name
        split = name.find("!", 1) + 1 or 1
        handle, suffix = name[:split], name[split:]
        if handle not in self.tags or not suffix or "!" in suffix:
            self.error("Invalid or unknown tag handle")
        return self.tags[handle] + self.uri(suffix)

    def property(self, props: Properties) -> None:
        if self.peek() == "&":
            if props.anchor:
                self.error("Multiple anchors on one node")
            props.anchor = self.name()
        else:
            if props.tag:
                self.error("Multiple tags on one node")
            props.tag = self.tag()

    def escape(self) -> str:
        code = self.peek()
        self.i += 1
        if code in ESCAPES:
            return ESCAPES[code]
        if code not in "xuU":
            self.error("Unknown escape sequence")
        width = {"x": 2, "u": 4, "U": 8}[code]
        digits = self.text[self.i : self.i + width]
        if len(digits) != width or not HEX.fullmatch(digits):
            self.error("Expected hexadecimal escape")
        value = int(digits, 16)
        if value > 0x10FFFF or 0xD800 <= value <= 0xDFFF:
            self.error("Invalid Unicode scalar")
        self.i += width
        return chr(value)

    def fold(self, parent: int, escaped: bool = False) -> str:
        n = 0
        while self.peek() == "\n":
            self.i += 1
            self.spaces()
            n += 1
        if self.boundary() or not self.indented(parent):
            self.error("Expected indented continuation")
        if n == 1 and not escaped:
            return " "
        return "\n" * (n - 1)

    def quoted(self, parent: int) -> Node:
        start = self.i
        quote = self.peek()
        stop = QUOTED_STOP[quote]
        self.i += 1
        parts = []
        while True:
            match = stop.search(self.text, self.i)
            if not match:
                self.i = self.length
                self.error("Unclosed quoted scalar")
            c = match[0]
            if match.start() > self.i:
                run = self.text[self.i : match.start()]
                # Trim only literal separation, never a preceding escaped space.
                parts.append(run.rstrip(SPACE) if c == "\n" else run)
            self.i = match.start()
            if c == "\n":
                parts.append(self.fold(parent))
                continue
            self.i += 1
            if c == quote:
                if quote != "'" or self.peek() != "'":
                    break
                parts.append("'")
                self.i += 1
            else:
                parts.append(self.fold(parent, True) if self.peek() == "\n" else self.escape())
        return Node("scalar", start, self.i, "".join(parts), quote)

    def _plain_breaks(self, parent: int, flow: bool) -> int:
        """Look ahead for a folded continuation, returning zero at a boundary."""
        count = 0
        while self.peek() == "\n":
            self.i += 1
            self.spaces()
            count += 1
        if (
            self.boundary()
            or not self.indented(parent)
            or self.peek() == "#"
            or (flow and self.peek() in FLOW)
            or self.indicator(":", flow)
        ):
            return 0
        return count

    def plain(self, parent: int, flow: bool) -> Node:
        start = self.i
        lead = self.peek()
        if lead in ",[]{}#&*!|>'\"%@\x60" or (lead == "-" and self.indicator("-", flow)):
            self.error("Illegal start of plain scalar")
        parts: list[str] = []
        pattern = FLOW_STOP if flow else PLAIN_STOP
        while True:
            line = self.i
            stop = pattern.search(self.text, line)
            self.i = stop.start() if stop else self.length
            content = self.text[line : self.i].rstrip(SPACE)
            if not content:
                self.error("Expected scalar")
            end = line + len(content)
            if not stop or stop[0] != "\n":
                break
            count = self._plain_breaks(parent, flow)
            if not count:
                break
            parts.extend((content, " " if count == 1 else "\n" * (count - 1)))
        self.i = end
        if parts:
            parts.append(content)
            content = "".join(parts)
        return Node("scalar", start, end, content, ":")
