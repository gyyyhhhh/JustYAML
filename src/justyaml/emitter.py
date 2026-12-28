"""Emit fresh flow-style YAML or splice one scalar into a source document."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Hashable, Iterable, Iterator, Sequence
from typing import Any

from .model import Document, LimitError, Node, YAMLError, location
from .parser import Parser
from .resolver import LEGACY, Resolver, Scalar, legacy_scalars, scalar
from .scanner import MAX_DEPTH, decode, encoding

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
        # The default loader normalizes plain whole decimals to integers.
        text = repr(value)
        return text + "e0" if text.endswith(".0") else text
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
        self._encoding = encoding(data) if isinstance(data, bytes) else None
        self._raw = decode(data)
        parser = Parser(self._raw)
        self.text = parser.text
        self.documents: tuple[Document, ...] = tuple(parser.documents())

    def render(self) -> str | bytes:
        """Return the current document in its original input type."""
        return self._raw.encode(self._encoding) if self._encoding else self._raw

    def _offsets(self, positions: Iterable[int]) -> Iterator[int]:
        """Map ordered source offsets to raw text in one pass over CRLF pairs."""
        shift = 0
        pair = self._raw.find("\r\n")
        for position in positions:
            while 0 <= pair < position + shift:
                shift += 1
                pair = self._raw.find("\r\n", pair + 2)
            yield position + shift

    def _candidate(self, raw: str) -> Stream:
        return Stream(raw.encode(self._encoding) if self._encoding else raw)

    def _commit(self, candidate: Stream) -> None:
        self._raw, self.text, self.documents = candidate._raw, candidate.text, candidate.documents

    def quote_legacy_booleans(self) -> int:
        """Quote plain YAML 1.1 boolean words in keys and values. Return the edit count."""
        positions = (
            pos for node in legacy_scalars(self.documents) for pos in (node.start, node.end)
        )
        pieces = []
        start = 0
        for offset in self._offsets(positions):
            pieces.append(self._raw[start:offset])
            start = offset
        if not pieces:
            return 0
        count = len(pieces) // 2
        pieces.append(self._raw[start:])
        candidate = self._candidate('"'.join(pieces))
        resolver = Resolver(candidate.text, True, 100_000, 32)
        for doc in candidate.documents:
            resolver.anchors.clear()
            resolver.resolve(doc.root)
        self._commit(candidate)
        return count

    def _locate(self, path: Sequence[Hashable], document: int) -> tuple[Node, Node | None]:
        node = self.documents[document].root
        omitted_in = None
        for part in path:
            if node.kind == "seq" and isinstance(part, int):
                node = node.children[part]
            elif node.kind == "map":
                for index in range(0, len(node.children), 2):
                    key = node.children[index]
                    if key.kind == "scalar" and scalar(key, self.text) == part:
                        child = node.children[index + 1]
                        # With no colon, the zero-width value touches the end of the key.
                        if child.start == key.end:
                            omitted_in = node
                        node = child
                        break
                else:
                    raise KeyError(part)
            else:
                raise KeyError(part)
        if node.kind != "scalar":
            raise YAMLError("Only direct scalar values can be edited", self.text, node.start)
        return node, omitted_in

    def set(self, path: Sequence[Hashable], value: Scalar, *, document: int = 0) -> None:
        """Replace a scalar atomically. A failed edit leaves this stream unchanged."""
        node, omitted_in = self._locate(path, document)
        start, end = self._offsets((node.start, node.end))
        token = encode(value, node.style)
        if omitted_in is not None:
            token = ": " + token
            if omitted_in.style != "{}":
                # Explicit block keys take a value indicator on a separate line.
                _, column = location(self.text, omitted_in.start)
                if self.text[node.start - 1] == "\n":
                    start = next(self._offsets((node.start - 1,)))
                line_end = BREAKS.search(self._raw, start)
                start = end = line_end.start() if line_end else len(self._raw)
                newline = line_end or BREAKS.search(self._raw)
                token = (newline[0] if newline else "\n") + " " * (column - 1) + token
        elif start == end:
            token = " " + token
        elif node.style in "|>":
            body = self._raw[start:end]
            first = BREAKS.search(body)
            header = body[: first.start()] if first else body
            sep = re.search(r"[ \t]+#", header)
            if sep:
                token += header[sep.start() :]
            trailing = BREAKS.search(body, len(body.rstrip(" \t\r\n")))
            if trailing:
                token += body[trailing.start() :]
        raw = self._raw[:start] + token + self._raw[end:]
        candidate = self._candidate(raw)
        # Resolve the whole edited document to catch duplicate keys and dangling aliases.
        Resolver(candidate.text, True, 100_000, 32).resolve(candidate.documents[document].root)
        changed, _ = candidate._locate(path, document)
        actual = scalar(changed, candidate.text)
        if isinstance(value, float) and math.isnan(value):
            matches = isinstance(actual, float) and math.isnan(actual)
        else:
            matches = type(actual) is type(value) and actual == value
        if not matches:
            raise YAMLError("Value conflicts with node tag or style", self.text, node.start)
        self._commit(candidate)


def parse(data: str | bytes) -> Stream:
    """Build an editable stream without constructing any application objects."""
    return Stream(data)
