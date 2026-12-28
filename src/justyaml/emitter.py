"""Emit YAML or splice validated edits into an existing stream."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Hashable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from copy import copy
from dataclasses import dataclass, replace
from typing import Any, TypeVar, cast

from . import layout, query, serialize
from .model import Document, DuplicateKeyError, LimitError, Node, YAMLError, location
from .parser import Parser
from .resolver import LEGACY, Resolver, Scalar, Value, legacy_scalars, scalar
from .scanner import MAX_DEPTH, MAX_SIZE, decode, encoding
from .serialize import PLAIN, Style
from .source import BREAKS, Source, inline_trivia

# Preserve the original module namespace, including wildcard imports.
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


class _EmptyStreamError(YAMLError, IndexError):
    """Retain compatibility with callers catching a missing document by index."""


class _NoDefault:
    """Distinguish an omitted fallback from an explicit null."""


_MISSING = _NoDefault()
_KeyIndexes = dict[int, dict[Hashable, int]]
_Collection = list[Value] | dict[Hashable, Value]


@dataclass(frozen=True, slots=True)
class _Edit:
    path: tuple[Hashable, ...]
    node: Node
    omitted_in: Node | None
    value: Scalar


def encode(value: Scalar, style: str = "") -> str:
    """Encode one scalar, honoring the editor's output limit."""
    return serialize.encode(value, style, MAX_SIZE)


def dump(value: object, *, style: Style = "flow", indent: int = 2, sort_keys: bool = False) -> str:
    """Serialize one value with a final LF, optionally in indented block style."""
    return serialize.dump(value, encode, MAX_SIZE, style, indent, sort_keys)


def _lookup_key(value: Hashable) -> Hashable:
    """Canonical typed scalar or compound key, including NaNs and signed zeros."""
    if isinstance(value, float):
        return float, value.hex()
    if isinstance(value, tuple):
        return tuple, tuple(map(_lookup_key, value))
    if isinstance(value, frozenset):
        return frozenset, frozenset(map(_lookup_key, value))
    return type(value), value


def _canonical(key: Hashable) -> Hashable:
    # Resolver always uses math.nan, which also permits normal dict lookup.
    return math.nan if isinstance(key, float) and math.isnan(key) else key


class Stream:
    """Concrete syntax with original trivia, line endings and immutable node snapshots."""

    def __init__(self, data: str | bytes, *, validate: bool = False) -> None:
        codec = encoding(data) if isinstance(data, bytes) else None
        self._from_raw(decode(data), codec, validate)

    def _from_raw(self, raw: str, codec: str | None, validate: bool) -> None:
        self._indexes: _KeyIndexes = {}
        self._encoding = codec
        parser = Parser(raw)
        self.text = parser.text
        self._source = Source(raw, self.text)
        documents = parser.documents()
        if validate:
            documents = Resolver(self.text).validated(documents)
        self.documents: tuple[Document, ...] = tuple(documents)

    def render(self) -> str | bytes:
        """Return the current document in its original input type."""
        return self._source.raw.encode(self._encoding) if self._encoding else self._source.raw

    def _candidate(self, raw: str, *, validate: bool = False) -> Stream:
        # The source encoding is fixed for the lifetime of an edit. Check its
        # byte length without re-detecting a codec from the new first token.
        if len(raw) > MAX_SIZE or (self._encoding and len(raw.encode(self._encoding)) > MAX_SIZE):
            raise LimitError("Input size limit exceeded")
        candidate = Stream.__new__(Stream)
        candidate._from_raw(raw, self._encoding, validate)
        return candidate

    def _commit(self, candidate: Stream) -> None:
        self._source, self.text, self.documents = (
            candidate._source,
            candidate.text,
            candidate.documents,
        )
        self._indexes = candidate._indexes

    def _check_snapshot(self, original: tuple[Document, ...]) -> None:
        if self.documents is not original:
            raise YAMLError("Stream changed during an edit")

    @contextmanager
    def transaction(self) -> Iterator[Stream]:
        """Stage edits in isolation. Commit on normal exit if this stream is unchanged."""
        original = self.documents
        # Nodes and source strings are immutable. Each edit replaces the draft's
        # snapshot, so neither opening nor committing needs to reparse the stream.
        draft = copy(self)
        yield draft
        self._check_snapshot(original)
        self._commit(draft)

    def quote_legacy_booleans(self) -> int:
        """Quote plain YAML 1.1 boolean words in keys and values. Return the edit count."""
        positions = (
            pos for node in legacy_scalars(self.documents) for pos in (node.start, node.end)
        )
        pieces = []
        start = 0
        for offset in self._source.offsets(positions):
            pieces.append(self._source.raw[start:offset])
            start = offset
        if not pieces:
            return 0
        count = len(pieces) // 2
        pieces.append(self._source.raw[start:])
        self._commit(self._candidate('"'.join(pieces), validate=True))
        return count

    def _key_index(self, node: Node) -> dict[Hashable, int]:
        """Index only visited mappings, once per syntax snapshot."""
        if id(node) not in self._indexes:
            keys: dict[Hashable, int] = {}
            for i in range(0, len(node.children), 2):
                key = node.children[i]
                if key.kind == "scalar":
                    keys.setdefault(_lookup_key(scalar(key, self.text, preserve_floats=False)), i)
            self._indexes[id(node)] = keys
        return self._indexes[id(node)]

    def _walk(self, path: Sequence[Hashable], document: int) -> tuple[Node, Node | None]:
        node = self.documents[document].root
        omitted_in = None
        for part in path:
            if node.kind == "seq" and isinstance(part, int):
                if type(part) is not int:
                    raise TypeError("A sequence index must be an integer")
                node = node.children[part]
            elif node.kind == "map":
                index = self._key_index(node)[_lookup_key(part)]
                child = node.children[index + 1]
                # With no colon, the zero-width value touches the end of the key.
                if child.start == node.children[index].end:
                    omitted_in = node
                node = child
            else:
                raise KeyError(part)
        return node, omitted_in

    def node(self, path: Sequence[Hashable], *, document: int = 0) -> Node:
        """Return the immutable syntax node at a direct path, without resolving it."""
        return self._walk(path, document)[0]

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
        default: _Default | _NoDefault = _MISSING,
        *,
        document: int = 0,
        preserve_floats: bool = False,
    ) -> Value | _Default:
        """Resolve the selected value. Without a default, missing paths raise."""
        try:
            node = self.node(path, document=document)
        except (KeyError, IndexError):
            if isinstance(default, _NoDefault):
                raise
            return default
        return query.read(
            self.text, self.documents[document].root, node, preserve_floats=preserve_floats
        )

    def _require_document(self) -> None:
        if not self.documents:
            raise _EmptyStreamError("Cannot edit an empty stream")

    def _locate(self, path: Sequence[Hashable], document: int) -> tuple[Node, Node | None]:
        self._require_document()
        node, omitted_in = self._walk(path, document)
        if node.kind != "scalar":
            raise YAMLError("Only direct scalar values can be edited", self.text, node.start)
        return node, omitted_in

    def _replacement(self, edit: _Edit, start: int, end: int) -> tuple[int, int, str]:
        """Adjust the raw span and token for missing values and block scalar trivia."""
        token = encode(edit.value, edit.node.style)
        return self._source.span(edit.node, edit.omitted_in, start, end, token)

    def _splice(self, edits: Sequence[_Edit | layout.Change]) -> Stream:
        """Map all normalized positions to the original line endings in source order."""
        spans = (edit.node if isinstance(edit, _Edit) else edit for edit in edits)
        offsets = self._source.offsets(pos for span in spans for pos in (span.start, span.end))
        pieces: list[str] = []
        cursor = 0
        remaining = MAX_SIZE
        for edit in edits:
            start, end = next(offsets), next(offsets)
            if isinstance(edit, _Edit):
                start, end, token = self._replacement(edit, start, end)
            else:
                token = edit.text
                if "\n" in token:
                    token = token.replace("\n", self._source.newline_at(start))
            # Reject oversized batches before materializing a potentially huge join.
            remaining -= start - cursor + len(token)
            if remaining < 0:
                raise LimitError(
                    "Output size limit exceeded",
                    self.text,
                    edit.node.start if isinstance(edit, _Edit) else edit.start,
                )
            pieces.extend((self._source.raw[cursor:start], token))
            cursor = end
        pieces.append(self._source.raw[cursor:])
        return self._candidate("".join(pieces))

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
        serialize.check_style(style)
        if indent is not None:
            serialize.check_indent(indent)
        self._change(tuple(path), document, value, insert=True, style=style, indent=indent)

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
        serialize.check_style(style)
        if indent is not None:
            serialize.check_indent(indent)
        self._require_document()
        parts = tuple(path)
        original = self.documents
        node, omitted = self._walk(parts, document)
        parent = self.node(parts[:-1], document=document) if parts else None
        root = original[document].root
        _protect_aliases(root, node.children, self.text)
        block = (
            style == "block" and not (parent and parent.style) and serialize.block_collection(value)
        )
        start, end = self._source.offsets((node.start, node.end))
        if block:
            step = indent or layout.indent_step(self.text, node, parent)
            span = self._block_span(
                node, parent, omitted, start, end, value, step, indent is not None
            )
        else:
            token = (
                _token(value)
                if isinstance(value, (list, dict, tuple, frozenset))
                else encode(value, node.style)
            )
            if node.indentless:
                token = "  " + token
            span = self._source.span(node, omitted, start, end, token)
        self._check_snapshot(original)
        candidate = self._patched(span)
        changed = candidate.node(parts, document=document)
        if not _same(value, candidate.get(parts, document=document)):
            raise YAMLError("Value conflicts with node tag or style", self.text, node.start)
        self._check_change(candidate, document, node, changed)

    def _block_span(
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
        newline = self._source.newline_at(start)
        if omitted:
            column = layout.column(self.text, omitted) + step
            token = (
                newline + " " * column + _token(value, column, "block", step).replace("\n", newline)
            )
            return self._source.span(node, omitted, start, end, token)
        column, inline = layout.placement(self.text, node, parent, step)
        if explicit and parent and not inline and layout.own_line(self.text, node):
            column = layout.column(self.text, parent) + step
        elif node.indentless and not isinstance(value, list):
            column += step
        token = _token(value, column, "block", step).replace("\n", newline)
        if not inline:
            start, end, token = self._source.span(node, None, start, end, token)
            # A tab can separate a scalar or flow collection from the dash,
            # but only spaces may indent a new block in the same position.
            left = start
            while left and self._source.raw[left - 1] in " \t":
                left -= 1
            width = start - left + column - layout.column(self.text, node)
            return left, end, " " * (width - int(node.start == node.end)) + token
        # Keep an inline comment on the owning key or marker, above the new body.
        start, end, header, tail = inline_trivia(self._source.raw, node, start, end)
        return start, end, header + newline + " " * column + token + tail

    def _patched(self, span: tuple[int, int, str]) -> Stream:
        start, end, token = span
        return self._candidate(self._source.raw[:start] + token + self._source.raw[end:])

    def rename(self, path: Sequence[Hashable], new_key: Scalar, *, document: int = 0) -> None:
        """Rename one scalar key, preserving its mapping position and value syntax."""
        self._require_document()
        parts = tuple(path)
        if not parts:
            raise YAMLError("A mapping key needs a nonempty path")
        original = self.documents
        parent = self.node(parts[:-1], document=document)
        if parent.kind != "map":
            raise YAMLError("Expected a direct mapping", self.text, parent.start)
        index = self._key_index(parent)[_lookup_key(parts[-1])]
        node = parent.children[index]
        _protect_aliases(self.documents[document].root, (node,), self.text)
        start, end = self._source.offsets((node.start, node.end))
        token = encode(new_key, node.style)
        self._check_snapshot(original)
        if start == end and self._source.raw.startswith(":", start):
            # An implicit null key begins immediately before its colon.
            # An explicit empty key needs separation from its '?' or anchor.
            candidate = self._patched((start, end, token))
        else:
            candidate = self._patched(self._source.span(node, None, start, end, token))
        changed = candidate.node(parts[:-1], document=document).children[index]
        if not _same(new_key, scalar(changed, candidate.text, preserve_floats=False)):
            raise YAMLError("Key conflicts with node tag or style", self.text, node.start)
        self._check_change(candidate, document, node, changed)

    def _check_change(self, candidate: Stream, document: int, node: Node, changed: Node) -> None:
        # Compare with the original syntax containing only the intended change.
        # Resolving this reference also updates all aliases of an anchored target.
        root = self.documents[document].root
        expected = Resolver(candidate.text).resolve(_substitute(root, node, changed)).value
        self._verify(candidate, expected, node, document)

    def remove(self, path: Sequence[Hashable], *, document: int = 0) -> None:
        """Remove a mapping entry or sequence item without rewriting its siblings."""
        self._change(tuple(path), document, None, insert=False)

    def _change(
        self,
        path: tuple[Hashable, ...],
        document: int,
        value: Value,
        *,
        insert: bool,
        style: Style = "flow",
        indent: int | None = None,
    ) -> None:
        self._require_document()
        if not path:
            raise YAMLError("A collection entry needs a nonempty path")
        original = self.documents
        node, _ = self._walk(path[:-1], document)
        if node.kind not in ("map", "seq"):
            raise YAMLError("Expected a direct collection", self.text, node.start)
        # Mutate a private reference graph. This also updates aliases to the
        # parent and detects changes outside the intended subtree on reload.
        expected = Resolver(self.text).document(self.documents[document])
        collection = _parent(expected, path)
        key = _canonical(path[-1])
        if insert:
            step = indent or 2
            if style == "block" and not node.style and indent is None:
                parent = self.node(path[:-2], document=document) if len(path) > 1 else None
                step = layout.indent_step(self.text, node, parent)
            index, token = _insert_entry(collection, key, value, node, self.text, style, step)
            changes = layout.insert(self.text, node, index, token)
        else:
            index = _remove_entry(collection, key, node)
            stride = 2 if node.kind == "map" else 1
            targets = node.children[index * stride : (index + 1) * stride]
            _protect_aliases(original[document].root, targets, self.text)
            changes = layout.remove(self.text, node, index)
        self._check_snapshot(original)
        self._verify(self._splice(changes), expected, node, document)

    def _verify(self, candidate: Stream, expected: Value, node: Node, document: int) -> None:
        actual = Resolver(candidate.text).document(candidate.documents[document])
        if len(self.documents) != len(candidate.documents) or not _same(expected, actual):
            raise YAMLError("Edit would change other values", self.text, node.start)
        self._commit(candidate)

    def set_many(
        self, changes: Iterable[tuple[Sequence[Hashable], Scalar]], *, document: int = 0
    ) -> None:
        """Replace distinct scalar targets in one document, or leave the stream unchanged."""
        original = self.documents
        edits: dict[int, _Edit] = {}
        for path, value in changes:
            parts = tuple(path)
            self._check_snapshot(original)
            node, omitted_in = self._locate(parts, document)
            if node.start in edits:
                raise YAMLError("Repeated edit target", self.text, node.start)
            edits[node.start] = _Edit(parts, node, omitted_in, value)
        self._check_snapshot(original)
        if not edits:
            return

        candidate = self._splice([edits[pos] for pos in sorted(edits)])
        # Resolve the whole edited document to catch duplicate keys and dangling aliases.
        Resolver(candidate.text).document(candidate.documents[document])
        for edit in edits.values():
            changed, _ = candidate._locate(edit.path, document)
            actual = scalar(changed, candidate.text)
            if not _same(edit.value, actual):
                raise YAMLError(
                    "Value conflicts with node tag or style", self.text, edit.node.start
                )
        self._check_snapshot(original)
        self._commit(candidate)


def _substitute(root: Node, target: Node, changed: Node) -> Node:
    if root is target:
        return changed
    if not root.children or target.start < root.start or target.end > root.end:
        return root
    return replace(root, children=tuple(_substitute(n, target, changed) for n in root.children))


def _parent(expected: Value, path: tuple[Hashable, ...]) -> _Collection:
    # The syntax walk already verified each collection and key.
    for step in path[:-1]:
        if isinstance(expected, list):
            expected = expected[cast(int, step)]
        else:
            expected = cast(dict[Hashable, Value], expected)[_canonical(step)]
    return cast(_Collection, expected)


def _check_edit_value(value: Value) -> None:
    """Only call after the writer has bounded recursion and expansion."""
    if isinstance(value, (tuple, frozenset)):
        raise TypeError("Stream values must use lists and mappings")
    if isinstance(value, (list, dict)):
        for child in value if isinstance(value, list) else value.values():
            _check_edit_value(child)


def _token(value: Value, column: int = 0, style: Style = "flow", step: int = 2) -> str:
    if column > MAX_SIZE:
        raise LimitError("Output size limit exceeded")
    token = serialize.dump(value, encode, MAX_SIZE, style, step, False, column=column)
    _check_edit_value(value)
    return token[:-1]


def _insert_entry(
    parent: _Collection, key: Hashable, value: Value, node: Node, text: str, style: Style, step: int
) -> tuple[int, str]:
    block = style == "block" and not node.style
    if isinstance(parent, list):
        if type(key) is not int:
            raise TypeError("A sequence index must be an integer")
        if not 0 <= key <= len(parent):
            raise IndexError(key)
        parent.insert(key, value)
        token = (
            _token(value, layout.column(text, node) + 2, "block", step) if block else _token(value)
        )
        return key, token
    if key in parent:
        raise DuplicateKeyError("Duplicate mapping key", text, node.start)
    if not isinstance(key, (str, bool, int, float, type(None))):
        raise TypeError("A new mapping key must be a scalar")
    parent[key] = value
    if block:
        token = _token({key: value}, layout.column(text, node), "block", step)
    else:
        token = encode(key) + ": " + _token(value)
    return len(node.entry_starts), token


def _remove_entry(parent: _Collection, key: Hashable, node: Node) -> int:
    if isinstance(parent, list):
        if type(key) is not int:
            raise TypeError("A sequence index must be an integer")
        del parent[key]
        return key % len(node.children)
    # The validated mapping is in source order. Match dictionary semantics
    # even for a NaN key, which is unequal to itself.
    for index, item in enumerate(parent):
        if _lookup_key(item) == _lookup_key(key) and node.children[2 * index].kind == "scalar":
            del parent[key]
            return index
    raise KeyError(key)


def _protect_aliases(root: Node, removed_nodes: tuple[Node, ...], text: str) -> None:
    """Reject dangling aliases, including silent rebinding to an older equal anchor."""
    if "&" not in text or "*" not in text:
        return
    targets = {id(n) for n in removed_nodes}
    removed: set[str] = set()

    def visit(node: Node, deleting: bool) -> None:
        deleting = deleting or id(node) in targets
        if node.anchor:
            if deleting:
                removed.add(node.anchor)
            else:
                removed.discard(node.anchor)
        if not deleting and node.kind == "alias" and node.value in removed:
            raise YAMLError("Removing this anchor would change other values", text, node.start)
        for child in node.children:
            visit(child, deleting)

    visit(root, False)


def _same(left: Value, right: Value) -> bool:
    """Check types too. Python normally considers True, 1 and 1.0 equal."""
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(_same(a, b) for a, b in zip(left, right))
    if isinstance(left, dict) and isinstance(right, dict):
        indexed = {_lookup_key(k): value for k, value in right.items()}
        return len(left) == len(right) == len(indexed) and all(
            key in indexed and _same(value, indexed.pop(key))
            for k, value in left.items()
            for key in (_lookup_key(k),)
        )
    if isinstance(left, float) and isinstance(right, float):
        return left.hex() == right.hex()
    return type(left) is type(right) and left == right


def parse(data: str | bytes, *, validate: bool = False) -> Stream:
    """Build editable syntax. Set validate=True to also apply default loading checks."""
    return Stream(data, validate=validate)
