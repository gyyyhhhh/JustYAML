"""Emit flow-style YAML or splice edits into an existing stream."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Hashable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from copy import copy
from dataclasses import dataclass
from typing import Any, cast

from . import layout
from .model import Document, DuplicateKeyError, LimitError, Node, YAMLError, location
from .parser import Parser
from .resolver import LEGACY, Resolver, Scalar, Value, legacy_scalars, scalar
from .scanner import MAX_DEPTH, MAX_SIZE, decode, encoding

PLAIN = re.compile(r"[A-Za-z_][A-Za-z_0-9./-]*")
BREAKS = re.compile(r"\r\n|\r|\n")
_KeyIndexes = dict[int, dict[Hashable, int]]
_Collection = list[Value] | dict[Hashable, Value]


@dataclass(frozen=True, slots=True)
class _Edit:
    path: tuple[Hashable, ...]
    node: Node
    omitted_in: Node | None
    value: Scalar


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
    if len(value) > MAX_SIZE:
        raise LimitError("Output size limit exceeded")
    return _encode_string(value, style)


def _encode_string(value: str, style: str) -> str:
    """Preserve the preferred style when the resulting token remains a string."""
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
    remaining = MAX_SIZE - 1  # Final line break.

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
        token = encode(obj)
        charge(len(token))
        return token

    return emit(value, 0) + "\n"


class Stream:
    """Concrete syntax with original trivia, line endings and immutable node snapshots."""

    def __init__(self, data: str | bytes, *, validate: bool = False) -> None:
        self._encoding = encoding(data) if isinstance(data, bytes) else None
        self._raw = decode(data)
        parser = Parser(self._raw)
        self.text = parser.text
        documents = parser.documents()
        if validate:
            documents = Resolver(self.text).validated(documents)
        self.documents: tuple[Document, ...] = tuple(documents)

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

    def _candidate(self, raw: str, *, validate: bool = False) -> Stream:
        return Stream(raw.encode(self._encoding) if self._encoding else raw, validate=validate)

    def _commit(self, candidate: Stream) -> None:
        self._raw, self.text, self.documents = candidate._raw, candidate.text, candidate.documents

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
        for offset in self._offsets(positions):
            pieces.append(self._raw[start:offset])
            start = offset
        if not pieces:
            return 0
        count = len(pieces) // 2
        pieces.append(self._raw[start:])
        self._commit(self._candidate('"'.join(pieces), validate=True))
        return count

    def _walk(
        self, path: Sequence[Hashable], document: int, indexes: _KeyIndexes
    ) -> tuple[Node, Node | None]:
        node = self.documents[document].root
        omitted_in = None
        for part in path:
            if node.kind == "seq" and isinstance(part, int):
                if type(part) is not int:
                    raise TypeError("A sequence index must be an integer")
                node = node.children[part]
            elif node.kind == "map":
                # Index only visited mappings, once per syntax snapshot.
                if id(node) not in indexes:
                    keys: dict[Hashable, int] = {}
                    for i in range(0, len(node.children), 2):
                        key = node.children[i]
                        if key.kind == "scalar":
                            keys.setdefault(scalar(key, self.text), i)
                    indexes[id(node)] = keys
                index = indexes[id(node)][part]
                child = node.children[index + 1]
                # With no colon, the zero-width value touches the end of the key.
                if child.start == node.children[index].end:
                    omitted_in = node
                node = child
            else:
                raise KeyError(part)
        return node, omitted_in

    def _locate(
        self, path: Sequence[Hashable], document: int, indexes: _KeyIndexes
    ) -> tuple[Node, Node | None]:
        node, omitted_in = self._walk(path, document, indexes)
        if node.kind != "scalar":
            raise YAMLError("Only direct scalar values can be edited", self.text, node.start)
        return node, omitted_in

    def _replacement(self, edit: _Edit, start: int, end: int) -> tuple[int, int, str]:
        """Adjust the raw span and token for missing values and block scalar trivia."""
        node, omitted_in = edit.node, edit.omitted_in
        token = encode(edit.value, node.style)
        if omitted_in is not None:
            token = ": " + token
            if omitted_in.style != "{}":
                # Explicit block keys take a value indicator on a separate line.
                _, column = location(self.text, omitted_in.start)
                if self.text[node.start - 1] == "\n":
                    start -= 2 if self._raw.endswith("\r\n", 0, start) else 1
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
            # An all-blank scalar owns the header break and all indentation.
            # Only the last physical terminator separates it from the next node.
            content = body[len(header) :].rstrip(" \t\r\n")
            if content:
                trailing = BREAKS.search(body, len(header) + len(content))
            else:
                trailing = re.search(r"(?:\r\n?|\n)\Z", body)
            if trailing:
                token += body[trailing.start() :]
        return start, end, token

    def _splice(self, edits: Sequence[_Edit | layout.Change]) -> Stream:
        """Map all normalized positions to the original line endings in source order."""
        spans = (edit.node if isinstance(edit, _Edit) else edit for edit in edits)
        offsets = self._offsets(pos for span in spans for pos in (span.start, span.end))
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
                    token = token.replace("\n", self._newline_at(start))
            # Reject oversized batches before materializing a potentially huge join.
            remaining -= start - cursor + len(token)
            if remaining < 0:
                raise LimitError(
                    "Output size limit exceeded",
                    self.text,
                    edit.node.start if isinstance(edit, _Edit) else edit.start,
                )
            pieces.extend((self._raw[cursor:start], token))
            cursor = end
        pieces.append(self._raw[cursor:])
        return self._candidate("".join(pieces))

    def set(self, path: Sequence[Hashable], value: Scalar, *, document: int = 0) -> None:
        """Replace a scalar atomically. A failed edit leaves this stream unchanged."""
        self.set_many([(path, value)], document=document)

    def add(self, path: Sequence[Hashable], value: Value, *, document: int = 0) -> None:
        """Add a new mapping key or insert before a sequence index (length appends)."""
        self._change(tuple(path), document, value, insert=True)

    def remove(self, path: Sequence[Hashable], *, document: int = 0) -> None:
        """Remove a mapping entry or sequence item without rewriting its siblings."""
        self._change(tuple(path), document, None, insert=False)

    def _change(
        self, path: tuple[Hashable, ...], document: int, value: Value, *, insert: bool
    ) -> None:
        if not path:
            raise YAMLError("A collection entry needs a nonempty path")
        node, _ = self._walk(path[:-1], document, {})
        if node.kind not in ("map", "seq"):
            raise YAMLError("Expected a direct collection", self.text, node.start)
        # Mutate a private reference graph. This also updates aliases to the
        # parent and detects changes outside the intended subtree on reload.
        expected = Resolver(self.text).document(self.documents[document])
        parent = expected
        for step in path[:-1]:
            # The syntax walk above already verified each collection and key.
            if isinstance(parent, list):
                parent = parent[cast(int, step)]
            else:
                parent = cast(dict[Hashable, Value], parent)[step]
        collection = cast(_Collection, parent)
        key = path[-1]
        if insert:
            index, token = _insert_entry(collection, key, value, node, self.text)
            changes = layout.insert(self.text, node, index, token)
        else:
            index = _remove_entry(collection, key, node)
            _protect_aliases(self.documents[document].root, node, index, self.text)
            changes = layout.remove(self.text, node, index)
        candidate = self._splice(changes)
        actual = Resolver(candidate.text).document(candidate.documents[document])
        if len(self.documents) != len(candidate.documents) or not _same(expected, actual):
            raise YAMLError("Edit would change other values", self.text, node.start)
        self._commit(candidate)

    def _newline_at(self, start: int) -> str:
        prev = max(self._raw.rfind("\r", 0, start), self._raw.rfind("\n", 0, start))
        if prev >= 0:
            return "\r\n" if self._raw.endswith("\r\n", 0, prev + 1) else self._raw[prev]
        first = BREAKS.search(self._raw)
        return first[0] if first else "\n"

    def set_many(
        self, changes: Iterable[tuple[Sequence[Hashable], Scalar]], *, document: int = 0
    ) -> None:
        """Replace distinct scalar targets in one document, or leave the stream unchanged."""
        original = self.documents
        indexes: _KeyIndexes = {}
        edits: dict[int, _Edit] = {}
        for path, value in changes:
            parts = tuple(path)
            self._check_snapshot(original)
            node, omitted_in = self._locate(parts, document, indexes)
            if node.start in edits:
                raise YAMLError("Repeated edit target", self.text, node.start)
            edits[node.start] = _Edit(parts, node, omitted_in, value)
        self._check_snapshot(original)
        if not edits:
            return

        indexes.clear()
        candidate = self._splice([edits[pos] for pos in sorted(edits)])
        # Resolve the whole edited document to catch duplicate keys and dangling aliases.
        Resolver(candidate.text).document(candidate.documents[document])
        for edit in edits.values():
            changed, _ = candidate._locate(edit.path, document, indexes)
            actual = scalar(changed, candidate.text)
            if not _same(edit.value, actual):
                raise YAMLError(
                    "Value conflicts with node tag or style", self.text, edit.node.start
                )
        self._check_snapshot(original)
        self._commit(candidate)


def _insert_entry(
    parent: _Collection, key: Hashable, value: Value, node: Node, text: str
) -> tuple[int, str]:
    token = dump(value).removesuffix("\n")
    if isinstance(parent, list):
        if type(key) is not int:
            raise TypeError("A sequence index must be an integer")
        if not 0 <= key <= len(parent):
            raise IndexError(key)
        parent.insert(key, value)
        return key, token
    if key in parent:
        raise DuplicateKeyError("Duplicate mapping key", text, node.start)
    if not isinstance(key, (str, bool, int, float, type(None))):
        raise TypeError("A new mapping key must be a scalar")
    parent[key] = value
    return len(node.entry_starts), encode(key) + ": " + token


def _remove_entry(parent: _Collection, key: Hashable, node: Node) -> int:
    if isinstance(parent, list):
        if type(key) is not int:
            raise TypeError("A sequence index must be an integer")
        del parent[key]
        return key % len(node.children)
    # The validated mapping is in source order. Match dictionary semantics
    # even for a NaN key, which is unequal to itself.
    for index, item in enumerate(parent):
        if (item is key or item == key) and node.children[2 * index].kind == "scalar":
            del parent[key]
            return index
    raise KeyError(key)


def _protect_aliases(root: Node, parent: Node, index: int, text: str) -> None:
    """Reject dangling aliases, including silent rebinding to an older equal anchor."""
    if "&" not in text or "*" not in text:
        return
    stride = 2 if parent.kind == "map" else 1
    targets = {id(n) for n in parent.children[index * stride : (index + 1) * stride]}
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
        return left.keys() == right.keys() and all(_same(v, right[k]) for k, v in left.items())
    if isinstance(left, float) and isinstance(right, float):
        return left.hex() == right.hex()
    return type(left) is type(right) and left == right


def parse(data: str | bytes, *, validate: bool = False) -> Stream:
    """Build editable syntax. Set validate=True to also apply default loading checks."""
    return Stream(data, validate=validate)
