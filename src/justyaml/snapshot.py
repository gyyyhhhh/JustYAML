"""One parsed revision, its raw source and lazily indexed scalar paths."""

from __future__ import annotations

from collections.abc import Hashable, Sequence

from . import query
from .model import Document, LimitError, Node, YAMLError
from .parser import Parser
from .resolver import Resolver, Value, scalar
from .scanner import encoding
from .source import Source


class _EmptyStreamError(YAMLError, IndexError):
    """Retain compatibility with callers catching a missing document by index."""


_KeyIndexes = dict[int, dict[Hashable, int]]


def lookup_key(value: Hashable) -> Hashable:
    """Canonical typed scalar or compound key, including NaNs and signed zeros."""
    if type(value) is str:
        return value
    if isinstance(value, float):
        return float, value.hex()
    if isinstance(value, tuple):
        return tuple, tuple(map(lookup_key, value))
    if isinstance(value, frozenset):
        return frozenset, frozenset(map(lookup_key, value))
    return type(value), value


class Snapshot:
    def __init__(self, raw: str, codec: str | None, validate: bool = False) -> None:
        self._indexes: _KeyIndexes = {}
        self._encoding = codec
        parser = Parser(raw)
        self.text = parser.text
        self.source = Source(raw, self.text)
        documents = parser.documents()
        if validate:
            documents = Resolver(self.text).validated(documents)
        # Only editable streams retain document boundaries. Keep the public
        # syntax nodes and the streaming loader independent of edit metadata.
        self.bounds: list[tuple[int, int | None]] = []
        parsed = []
        for doc in documents:
            parsed.append(doc)
            self.bounds.append((parser.document_start, parser.document_end))
        self.documents: tuple[Document, ...] = tuple(parsed)

    def render(self) -> str | bytes:
        """Return the current document in its original input type."""
        return self.source.raw.encode(self._encoding) if self._encoding else self.source.raw

    def detectable(self, raw: str) -> str:
        """Keep a BOM-less stream recognizable after removing its first document."""
        if self._encoding and raw and encoding(raw[:4].encode(self._encoding)) != self._encoding:
            # An implicit document may now start with a non-ASCII character.
            return "---" + self.source.newline_at(0) + raw
        return raw

    def candidate(self, raw: str, limit: int, *, validate: bool = False) -> Snapshot:
        # The source encoding is fixed for the lifetime of an edit. Check its
        # byte length without re-detecting a codec from the new first token.
        if len(raw) > limit or (self._encoding and len(raw.encode(self._encoding)) > limit):
            raise LimitError("Input size limit exceeded")
        return Snapshot(raw, self._encoding, validate)

    def key_index(self, node: Node) -> dict[Hashable, int]:
        """Index only visited mappings, once per syntax snapshot."""
        if id(node) not in self._indexes:
            keys: dict[Hashable, int] = {}
            for i in range(0, len(node.children), 2):
                key = node.children[i]
                if key.kind == "scalar":
                    keys.setdefault(lookup_key(scalar(key, self.text, preserve_floats=False)), i)
            self._indexes[id(node)] = keys
        return self._indexes[id(node)]

    def walk(self, path: Sequence[Hashable], document: int) -> tuple[Node, Node | None]:
        node = self.documents[document].root
        omitted_in = None
        for part in path:
            if node.kind == "seq" and isinstance(part, int):
                if type(part) is not int:
                    raise TypeError("A sequence index must be an integer")
                node = node.children[part]
            elif node.kind == "map":
                index = self.key_index(node)[lookup_key(part)]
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
        return self.walk(path, document)[0]

    def require_document(self) -> None:
        if not self.documents:
            raise _EmptyStreamError("Cannot edit an empty stream")

    def locate(self, path: Sequence[Hashable], document: int) -> tuple[Node, Node | None]:
        self.require_document()
        node, omitted_in = self.walk(path, document)
        if node.kind != "scalar":
            raise YAMLError("Only direct scalar values can be edited", self.text, node.start)
        return node, omitted_in

    def read(self, node: Node, document: int, preserve_floats: bool = False) -> Value:
        return query.read(
            self.text, self.documents[document].root, node, preserve_floats=preserve_floats
        )
