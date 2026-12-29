"""Scalar spelling and budgeted YAML serialization, independent of the editor."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Sequence
from typing import Any, Literal

from .model import LimitError, YAMLError
from .resolver import BOOLEANS, DEFAULT_MAX_NODES, LEGACY, NULL, Scalar
from .scanner import MAX_DEPTH

PLAIN = re.compile(r"[A-Za-z_][A-Za-z_0-9./-]*")


def encode(value: Scalar, style: str, limit: int) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return _integer_token(value)
    if isinstance(value, float):
        return _float_token(value)
    if not isinstance(value, str):
        raise TypeError("Expected a scalar")
    return _encode_string(value, style, limit)


def _integer_token(value: int) -> str:
    if value.bit_length() > 2100:
        raise LimitError("Integer too large to emit")
    return str(value)


def _float_token(value: float) -> str:
    if math.isnan(value):
        return ".nan"
    if math.isinf(value):
        return "-.inf" if value < 0 else ".inf"
    # The default loader normalizes plain whole decimals to integers.
    text = repr(value)
    return text + "e0" if text.endswith(".0") else text


def _encode_string(value: str, style: str, limit: int) -> str:
    """Preserve the preferred style when the resulting token remains a string."""
    if len(value) > limit:
        raise LimitError("Output size limit exceeded")
    if style == "'" and value.isprintable():
        return "'" + value.replace("'", "''") + "'"
    if (
        style in ("", ":")
        and PLAIN.fullmatch(value)
        and not LEGACY.fullmatch(value)
        and value not in NULL
        and value not in BOOLEANS
    ):
        return value
    if re.search(r"[\ud800-\udfff]", value):
        raise YAMLError("Surrogate in scalar")
    result = json.dumps(value, ensure_ascii=False)
    return re.sub(r"[\x7f-\x9f\ufffe\uffff]", lambda m: f"\\u{ord(m[0]):04x}", result)


Style = Literal["flow", "block"]
Multiline = Literal["quoted", "block"]
_CONTENT = re.compile(r"(?m)^(?=.)")


def check_style(style: Style) -> None:
    if style not in ("flow", "block"):
        raise ValueError("style must be 'flow' or 'block'")


def check_indent(indent: int) -> None:
    if type(indent) is not int or indent < 1:
        raise ValueError("indent must be a positive integer")


def block_collection(value: object) -> bool:
    return isinstance(value, (dict, list, tuple, frozenset)) and bool(value)


def _order(row: tuple[str, Any, Any]) -> tuple[str, Any]:
    """Sort simple keys by value. Use YAML spelling for compound or mixed keys."""
    token, _, key = row
    return type(key).__name__, key if isinstance(key, (int, float, str)) else token


class Writer:
    """Reserve output space before joining children or allocating indentation."""

    def __init__(
        self,
        encoder: Callable[[Scalar], str],
        limit: int,
        indent: int,
        sort_keys: bool,
        style: Style,
        multiline: Multiline,
    ) -> None:
        check_style(style)
        check_indent(indent)
        self.encode = encoder
        self.indent = indent
        self.sort_keys = sort_keys
        self.remaining = limit - 1
        self.nodes = DEFAULT_MAX_NODES
        self.block = style == "block"
        if multiline not in ("quoted", "block"):
            raise ValueError("multiline must be 'quoted' or 'block'")
        self.literal = multiline == "block"

    def charge(self, count: int) -> None:
        self.remaining -= count
        if self.remaining < 0:
            raise LimitError("Output size limit exceeded")

    def newline(self, column: int) -> str:
        self.charge(1 + column)
        return "\n" + " " * column

    def emit(self, obj: Any, depth: int, column: int, block: bool) -> str:
        self.nodes -= 1
        if self.nodes < 0 or depth > MAX_DEPTH:
            raise LimitError("Emission limit exceeded or recursive value")
        if isinstance(obj, (list, tuple)):
            if block and obj:
                return self.sequence(obj, depth, column)
            self.charge(2 + 2 * max(0, len(obj) - 1))
            return "[" + ", ".join(self.emit(v, depth + 1, 0, False) for v in obj) + "]"
        if isinstance(obj, (dict, frozenset)):
            return self.mapping(obj, depth, column, block)
        if block and self.literal and isinstance(obj, str) and self._can_literal(obj):
            return self._literal(obj, column)
        token = self.encode(obj)
        self.charge(len(token.encode("utf-8")) if self.block else len(token))
        return token

    def _can_literal(self, value: str) -> bool:
        if len(value) > self.remaining:
            raise LimitError("Output size limit exceeded")
        return "\n" in value and value.replace("\n", "").isprintable()

    def _literal(self, value: str, column: int) -> str:
        """The next sibling or final LF supplies the last physical break."""
        body = value.removesuffix("\n")
        chomp = "-" if not value.endswith("\n") else "+" if not body or body.endswith("\n") else ""
        explicit = body.startswith((" ", "\n"))
        step = min(9, self.indent) if explicit else self.indent
        header = "|" + (str(step) if explicit else "") + chomp + "\n"
        self.charge(len(header) + len(body.encode("utf-8")))
        occupied = sum(1 for _ in _CONTENT.finditer(body))
        if not occupied:
            return header + body
        self.charge(occupied * (column + step))
        return header + _CONTENT.sub(" " * (column + step), body)

    def sequence(self, seq: Sequence[Any], depth: int, column: int) -> str:
        self.charge(2 * len(seq))  # "- " at the start of each entry.
        parts: list[str] = []
        for item in seq:
            if parts:
                parts.append(self.newline(column))
            parts.append(
                "- "
                + self.emit(item, depth + 1, column if isinstance(item, str) else column + 2, True)
            )
        return "".join(parts)

    def mapping(
        self, obj: dict[Any, Any] | frozenset[Any], depth: int, column: int, block: bool
    ) -> str:
        if len(obj) * 2 > self.nodes:
            raise LimitError("Emission limit exceeded or recursive value")
        if not block or not obj:
            self.charge(2 + 2 * max(0, len(obj) - 1) + 2 * len(obj))
        pairs = obj.items() if isinstance(obj, dict) else obj
        rows = [(self.emit(k, depth + 1, 0, False), v, k) for k, v in pairs]
        if self.sort_keys or isinstance(obj, frozenset):
            rows.sort(key=_order)
        if block and obj:
            return self.entries(rows, depth, column)
        fields = (k + ": " + self.emit(v, depth + 1, 0, False) for k, v, _ in rows)
        return "{" + ", ".join(fields) + "}"

    def entries(self, rows: list[tuple[str, Any, Any]], depth: int, column: int) -> str:
        parts: list[str] = []
        for key, value, _ in rows:
            if parts:
                parts.append(self.newline(column))
            if len(key) > 1024 or key.startswith(("[", "{")):
                self.charge(2)
                key = "? " + key + self.newline(column)
            if block_collection(value):
                self.charge(1)
                child = column + self.indent
                separator = ":" + self.newline(child)
            else:
                self.charge(2)
                child = column
                separator = ": "
            parts.append(key + separator + self.emit(value, depth + 1, child, True))
        return "".join(parts)


def dump(
    value: object,
    encoder: Callable[[Scalar], str],
    limit: int,
    style: Style,
    indent: int,
    sort_keys: bool,
    *,
    column: int = 0,
    multiline: Multiline = "quoted",
) -> str:
    writer = Writer(encoder, limit, indent, sort_keys, style, multiline)
    return writer.emit(value, 0, column, style == "block") + "\n"
