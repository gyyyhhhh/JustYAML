"""Emit YAML or splice validated edits into an existing stream."""

from __future__ import annotations

import dataclasses
import json
import math
import re
from collections.abc import Hashable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from copy import copy
from dataclasses import dataclass
from typing import Any, TypeVar, cast

from . import documents as document_edits
from . import layout, query, serialize, source, structure
from .model import Document, DuplicateKeyError, LimitError, Node, YAMLError, location
from .parser import Parser
from .patch import Planner, quote
from .resolver import LEGACY, Resolver, Scalar, Value, legacy_scalars, scalar
from .scanner import MAX_DEPTH, MAX_SIZE, decode, encoding
from .serialize import PLAIN, Multiline, Style
from .snapshot import Snapshot
from .source import BREAKS

# Preserve the original module namespace, including wildcard imports.
Source = source.Source
inline_trivia = source.inline_trivia
replace = dataclasses.replace
_same = structure.same
__all__ = [
    "BREAKS",
    "LEGACY",
    "MAX_DEPTH",
    "MAX_SIZE",
    "PLAIN",
    "Any",
    "Document",
    "DuplicateKeyError",
    "Hashable",
    "Iterable",
    "Iterator",
    "LimitError",
    "Node",
    "Parser",
    "Resolver",
    "Scalar",
    "Sequence",
    "Stream",
    "Value",
    "YAMLError",
    "annotations",
    "cast",
    "contextmanager",
    "copy",
    "dataclass",
    "decode",
    "dump",
    "encode",
    "encoding",
    "json",
    "layout",
    "legacy_scalars",
    "location",
    "math",
    "parse",
    "re",
    "scalar",
]

_Default = TypeVar("_Default")


_MISSING = query.NoDefault()


def encode(value: Scalar, style: str = "") -> str:
    """Encode one scalar, honoring the editor's output limit."""
    return serialize.encode(value, style, MAX_SIZE)


def dump(
    value: object,
    *,
    style: Style = "flow",
    indent: int = 2,
    sort_keys: bool = False,
    multiline: Multiline = "quoted",
) -> str:
    """Serialize one value with a final LF, optionally in indented block style."""
    return serialize.dump(value, encode, MAX_SIZE, style, indent, sort_keys, multiline=multiline)


class Stream:
    """Concrete syntax with original trivia, line endings and immutable node snapshots."""

    def __init__(self, data: str | bytes, *, validate: bool = False) -> None:
        codec = encoding(data) if isinstance(data, bytes) else None
        self._snapshot = Snapshot(decode(data), codec, validate)

    @property
    def text(self) -> str:
        return self._snapshot.text

    @property
    def documents(self) -> tuple[Document, ...]:
        return self._snapshot.documents

    def render(self) -> str | bytes:
        """Return the current stream in its original input type."""
        return self._snapshot.render()

    def _commit(self, original: Snapshot, candidate: Snapshot) -> None:
        if self._snapshot is not original:
            raise YAMLError("Stream changed during an edit")
        self._snapshot = candidate

    @contextmanager
    def transaction(self) -> Iterator[Stream]:
        """Stage edits in isolation. Commit on normal exit if this stream is unchanged."""
        original = self._snapshot
        draft = copy(self)
        yield draft
        self._commit(original, draft._snapshot)

    def quote_legacy_booleans(self) -> int:
        """Quote plain YAML 1.1 boolean words in keys and values. Return the edit count."""
        original = self._snapshot
        candidate, count = quote(original, MAX_SIZE)
        self._commit(original, candidate)
        return count

    def node(self, path: Sequence[Hashable], *, document: int = 0) -> Node:
        """Return the immutable syntax node at a direct path, without resolving it."""
        return self._snapshot.node(path, document=document)

    def exists(self, path: Sequence[Hashable], *, document: int = 0) -> bool:
        """Check a direct syntax path. An explicit or omitted null also exists."""
        try:
            self.node(path, document=document)
        except (KeyError, IndexError):
            return False
        return True

    def get(
        self,
        path: Sequence[Hashable],
        default: _Default | query.NoDefault = _MISSING,
        *,
        document: int = 0,
        preserve_floats: bool = False,
    ) -> Value | _Default:
        """Resolve the selected value. Without a default, missing paths raise."""
        snapshot = self._snapshot
        try:
            node = snapshot.node(path, document=document)
        except (KeyError, IndexError):
            if isinstance(default, query.NoDefault):
                raise
            return default
        return snapshot.read(node, document, preserve_floats)

    def append_document(self, value: Value, *, style: Style = "block", indent: int = 2) -> None:
        """Append a document, preserving encoding and validating every document."""
        original = self._snapshot
        token = dump(value, style=style, indent=indent)
        self._commit(original, document_edits.append(original, value, token, MAX_SIZE))

    def remove_document(self, document: int = -1) -> None:
        """Remove a document by index and keep adjacent comments and separators."""
        original = self._snapshot
        self._commit(original, document_edits.remove(original, document, MAX_SIZE))

    def _planner(self, style: Style = "flow", indent: int | None = None) -> Planner:
        serialize.check_style(style)
        if indent is not None:
            serialize.check_indent(indent)
        return Planner(self._snapshot, encode, MAX_SIZE)

    def set(self, path: Sequence[Hashable], value: Scalar, *, document: int = 0) -> None:
        """Replace a scalar atomically. A failed edit leaves this stream unchanged."""
        self.set_many([(path, value)], document=document)

    def add(
        self,
        path: Sequence[Hashable],
        value: Value,
        *,
        document: int = 0,
        style: Style = "flow",
        indent: int | None = None,
    ) -> None:
        """Add a new mapping key or insert before a sequence index (length appends)."""
        plan = self._planner(style, indent)
        self._commit(
            plan.original,
            plan.change(tuple(path), document, value, insert=True, style=style, indent=indent),
        )

    def replace(
        self,
        path: Sequence[Hashable],
        value: Value,
        *,
        document: int = 0,
        style: Style = "flow",
        indent: int | None = None,
    ) -> None:
        """Replace a direct scalar, reference or collection without moving its key."""
        plan = self._planner(style, indent)
        self._commit(
            plan.original, plan.replace(path, value, document=document, style=style, indent=indent)
        )

    def rename(self, path: Sequence[Hashable], new_key: Scalar, *, document: int = 0) -> None:
        """Rename one scalar key, preserving its mapping position and value syntax."""
        plan = self._planner()
        self._commit(plan.original, plan.rename(path, new_key, document=document))

    def remove(self, path: Sequence[Hashable], *, document: int = 0) -> None:
        """Remove a mapping entry or sequence item without rewriting its siblings."""
        plan = self._planner()
        self._commit(plan.original, plan.change(tuple(path), document, None, insert=False))

    def set_many(
        self, changes: Iterable[tuple[Sequence[Hashable], Scalar]], *, document: int = 0
    ) -> None:
        """Replace distinct scalar targets in one document, or leave the stream unchanged."""
        plan = self._planner()
        self._commit(plan.original, plan.set_many(changes, document=document))


def parse(data: str | bytes, *, validate: bool = False) -> Stream:
    """Build editable syntax. Set validate=True to also apply default loading checks."""
    return Stream(data, validate=validate)
