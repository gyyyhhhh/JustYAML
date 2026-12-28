"""Emit fresh flow-style YAML or splice one scalar into a source document."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Hashable, Sequence
from typing import Any

from .model import Document, LimitError, Node, YAMLError
from .parser import Parser
from .resolver import LEGACY, Resolver, Scalar, scalar
from .scanner import MAX_DEPTH, decode

PLAIN = re.compile(r"[A-Za-z_][A-Za-z_0-9./-]*")
BREAKS = re.compile(r"\r\n|\r|\n")


def encode(value: Scalar, style: str = "") -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        if value.bit_length() > 2100:
            raise LimitError("Integer too large to emit")
        return str(value)
    if isinstance(value, float):
        if math.isnan(value):
            return ".nan"
        if math.isinf(value):
            return "-.inf" if value < 0 else ".inf"
        return repr(value)
    if not isinstance(value, str):
        raise TypeError("Expected a scalar")
    if style == "'" and value.isprintable():
        return "'" + value.replace("'", "''") + "'"
    if (
        style in ("", ":")
        and PLAIN.fullmatch(value)
        and not LEGACY.fullmatch(value)
        and scalar(Node("scalar", 0, len(value), value, ":"), value) == value
    ):
        return value
    if re.search(r"[\ud800-\udfff]", value):
        raise YAMLError("Surrogate in scalar")
    result = json.dumps(value, ensure_ascii=False)
    return re.sub(r"[\x7f-\x9f\ufffe\uffff]", lambda m: f"\\u{ord(m[0]):04x}", result)


def dump(value: object) -> str:
    """Serialize a scalar or a nested list, tuple or dictionary, with a final LF."""
    budget = 100_000

    def emit(obj: Any, depth: int) -> str:
        nonlocal budget
        budget -= 1
        if budget < 0 or depth > MAX_DEPTH:
            raise LimitError("Emission limit exceeded or recursive value")
        if isinstance(obj, (list, tuple)):
            return "[" + ", ".join(emit(v, depth + 1) for v in obj) + "]"
        if isinstance(obj, dict):
            pairs = (emit(k, depth + 1) + ": " + emit(v, depth + 1) for k, v in obj.items())
            return "{" + ", ".join(pairs) + "}"
        return encode(obj)

    return emit(value, 0) + "\n"


class Stream:
    """Concrete syntax with original trivia, line endings and immutable node snapshots."""

    def __init__(self, data: str | bytes) -> None:
        self._binary = isinstance(data, bytes)
        self._raw = decode(data)
        parser = Parser(self._raw)
        self.text = parser.text
        self.documents: tuple[Document, ...] = tuple(parser.documents())

    def render(self) -> str | bytes:
        """Return the current document in its original input type."""
        return self._raw.encode("utf-8") if self._binary else self._raw

    def _offset(self, position: int) -> int:
        # Node spans count CRLF as one character. Keep mixed newline styles intact.
        if "\r\n" not in self._raw:
            return position
        for match in re.finditer("\r\n", self._raw):
            if match.start() >= position:
                break
            position += 1
        return position

    def _locate(self, path: Sequence[Hashable], document: int) -> Node:
        node = self.documents[document].root
        for part in path:
            if node.kind == "seq" and isinstance(part, int):
                node = node.children[part]
            elif node.kind == "map":
                for index in range(0, len(node.children), 2):
                    key = node.children[index]
                    if key.kind == "scalar" and scalar(key, self.text) == part:
                        node = node.children[index + 1]
                        break
                else:
                    raise KeyError(part)
            else:
                raise KeyError(part)
        if node.kind != "scalar":
            raise YAMLError("Only direct scalar values can be edited", self.text, node.start)
        return node

    def set(self, path: Sequence[Hashable], value: Scalar, *, document: int = 0) -> None:
        """Replace a scalar atomically. A failed edit leaves this stream unchanged."""
        node = self._locate(path, document)
        start, end = self._offset(node.start), self._offset(node.end)
        token = encode(value, node.style)
        if start == end:
            token = " " + token
        elif node.style in "|>":
            body = self._raw[start:end]
            first = BREAKS.search(body)
            header = body[: first.start()] if first else body
            sep = re.search(r"[ \t]+#", header)
            if sep:
                token += header[sep.start() :]
            if first:
                token += first[0]
        raw = self._raw[:start] + token + self._raw[end:]
        candidate = Stream(raw)
        # Resolve the whole edited document to catch duplicate keys and dangling aliases.
        Resolver(candidate.text, True, 100_000, 32).resolve(candidate.documents[document].root)
        changed = candidate._locate(path, document)
        actual = scalar(changed, candidate.text)
        if type(actual) is not type(value) or (actual != value and actual is not value):
            raise YAMLError("Value conflicts with node tag or style", self.text, node.start)
        self._raw, self.text, self.documents = raw, candidate.text, candidate.documents


def parse(data: str | bytes) -> Stream:
    """Build an editable stream without constructing any application objects."""
    return Stream(data)
