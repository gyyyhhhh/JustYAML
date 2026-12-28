"""Scalar spelling and budgeted YAML serialization, independent of the editor."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable
from typing import Any

from .model import LimitError, Node, YAMLError
from .resolver import LEGACY, Scalar, scalar
from .scanner import MAX_DEPTH

PLAIN = re.compile(r"[A-Za-z_][A-Za-z_0-9./-]*")


def encode(value: Scalar, style: str, limit: int) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        if value.bit_length() > 2100:
            raise LimitError("Integer too large to emit")
        return str(value)
    if isinstance(value, float):
        return _float_token(value)
    if not isinstance(value, str):
        raise TypeError("Expected a scalar")
    return _encode_string(value, style, limit)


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
        and scalar(Node("scalar", 0, len(value), value, ":"), value) == value
    ):
        return value
    if re.search(r"[\ud800-\udfff]", value):
        raise YAMLError("Surrogate in scalar")
    result = json.dumps(value, ensure_ascii=False)
    return re.sub(r"[\x7f-\x9f\ufffe\uffff]", lambda m: f"\\u{ord(m[0]):04x}", result)


def dump(value: object, encoder: Callable[[Scalar], str], limit: int) -> str:
    """Serialize a scalar or a nested list, tuple or dictionary, with a final LF."""
    budget = 100_000
    remaining = limit - 1  # Final line break.

    def charge(size: int) -> None:
        nonlocal remaining
        remaining -= size
        if remaining < 0:
            raise LimitError("Output size limit exceeded")

    def emit(obj: Any, depth: int) -> str:
        nonlocal budget
        budget -= 1
        if budget < 0 or depth > MAX_DEPTH:
            raise LimitError("Emission limit exceeded or recursive value")
        if isinstance(obj, (list, tuple)):
            charge(2 + 2 * max(0, len(obj) - 1))  # Brackets and separators.
            return "[" + ", ".join(emit(v, depth + 1) for v in obj) + "]"
        if isinstance(obj, dict):
            charge(2 + 2 * max(0, len(obj) - 1) + 2 * len(obj))  # Also count ": ".
            pairs = (emit(k, depth + 1) + ": " + emit(v, depth + 1) for k, v in obj.items())
            return "{" + ", ".join(pairs) + "}"
        token = encoder(obj)
        charge(len(token))
        return token

    return emit(value, 0) + "\n"
