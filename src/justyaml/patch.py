"""Plan and verify a new snapshot before returning it to the stream."""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass

from . import layout, serialize, structure
from .model import LimitError, Node, YAMLError
from .resolver import Resolver, Scalar, Value, legacy_scalars, scalar
from .serialize import Style
from .snapshot import Snapshot, lookup_key
from .structure import same


@dataclass(frozen=True, slots=True)
class _Edit:
    path: tuple[Hashable, ...]
    node: Node
    omitted_in: Node | None
    value: Scalar


def quote(original: Snapshot, limit: int) -> tuple[Snapshot, int]:
    positions = (
        pos for node in legacy_scalars(original.documents) for pos in (node.start, node.end)
    )
    pieces = []
    start = 0
    for offset in original.source.offsets(positions):
        pieces.append(original.source.raw[start:offset])
        start = offset
    if not pieces:
        return original, 0
    count = len(pieces) // 2
    pieces.append(original.source.raw[start:])
    return original.candidate('"'.join(pieces), limit, validate=True), count


class Planner:
    def __init__(
        self, original: Snapshot, encode: Callable[[Scalar, str], str], limit: int
    ) -> None:
        self.original = original
        self.source = original.source
        self.text = original.text
        self.documents = original.documents
        self.limit = limit
        self.tokens = structure.Tokens(self.source, encode, limit)
        self.encode = encode

    def _candidate(self, raw: str) -> Snapshot:
        return self.original.candidate(raw, self.limit)

    def _replacement(self, edit: _Edit, start: int, end: int) -> tuple[int, int, str]:
        """Adjust the raw span and token for missing values and block scalar trivia."""
        token = self.encode(edit.value, edit.node.style)
        return self.source.span(edit.node, edit.omitted_in, start, end, token)

    def _splice(self, edits: Sequence[_Edit | layout.Change]) -> Snapshot:
        """Map all normalized positions to the original line endings in source order."""
        spans = (edit.node if isinstance(edit, _Edit) else edit for edit in edits)
        offsets = self.source.offsets(pos for span in spans for pos in (span.start, span.end))
        pieces: list[str] = []
        cursor = 0
        remaining = self.limit
        for edit in edits:
            start, end = next(offsets), next(offsets)
            if isinstance(edit, _Edit):
                start, end, token = self._replacement(edit, start, end)
            else:
                token = edit.text
                if "\n" in token:
                    token = token.replace("\n", self.source.newline_at(start))
            # Reject oversized batches before materializing a potentially huge join.
            remaining -= start - cursor + len(token)
            if remaining < 0:
                raise LimitError(
                    "Output size limit exceeded",
                    self.text,
                    edit.node.start if isinstance(edit, _Edit) else edit.start,
                )
            pieces.extend((self.source.raw[cursor:start], token))
            cursor = end
        pieces.append(self.source.raw[cursor:])
        return self._candidate("".join(pieces))

    def replace(
        self,
        path: Sequence[Hashable],
        value: Value,
        *,
        document: int = 0,
        style: Style = "flow",
        indent: int | None = None,
    ) -> Snapshot:
        """Replace a direct scalar, reference or collection without moving its key."""
        self.original.require_document()
        parts = tuple(path)
        node, omitted = self.original.walk(parts, document)
        parent = self.original.node(parts[:-1], document=document) if parts else None
        root = self.documents[document].root
        structure.protect_aliases(root, node.children, self.text)
        block = (
            style == "block" and not (parent and parent.style) and serialize.block_collection(value)
        )
        start, end = self.source.offsets((node.start, node.end))
        if block:
            step = indent or layout.indent_step(self.text, node, parent)
            span = self.tokens.block_span(
                node, parent, omitted, start, end, value, step, indent is not None
            )
        else:
            token = (
                self.tokens.token(value)
                if isinstance(value, (list, dict, tuple, frozenset))
                else self.encode(value, node.style)
            )
            if node.indentless:
                token = "  " + token
            span = self.source.span(node, omitted, start, end, token)
        candidate = self._patched(span)
        changed = candidate.node(parts, document=document)
        if not same(value, candidate.read(changed, document)):
            raise YAMLError("Value conflicts with node tag or style", self.text, node.start)
        return self._check_change(candidate, document, node, changed)

    def _patched(self, span: tuple[int, int, str]) -> Snapshot:
        start, end, token = span
        return self._candidate(self.source.raw[:start] + token + self.source.raw[end:])

    def rename(self, path: Sequence[Hashable], new_key: Scalar, *, document: int = 0) -> Snapshot:
        """Rename one scalar key, preserving its mapping position and value syntax."""
        self.original.require_document()
        parts = tuple(path)
        if not parts:
            raise YAMLError("A mapping key needs a nonempty path")
        parent = self.original.node(parts[:-1], document=document)
        if parent.kind != "map":
            raise YAMLError("Expected a direct mapping", self.text, parent.start)
        index = self.original.key_index(parent)[lookup_key(parts[-1])]
        node = parent.children[index]
        structure.protect_aliases(self.documents[document].root, (node,), self.text)
        start, end = self.source.offsets((node.start, node.end))
        token = self.encode(new_key, node.style)
        if start == end and self.source.raw.startswith(":", start):
            # An implicit null key begins immediately before its colon.
            # An explicit empty key needs separation from its '?' or anchor.
            candidate = self._patched((start, end, token))
        else:
            candidate = self._patched(self.source.span(node, None, start, end, token))
        changed = candidate.node(parts[:-1], document=document).children[index]
        if not same(new_key, scalar(changed, candidate.text, preserve_floats=False)):
            raise YAMLError("Key conflicts with node tag or style", self.text, node.start)
        return self._check_change(candidate, document, node, changed)

    def _check_change(
        self, candidate: Snapshot, document: int, node: Node, changed: Node
    ) -> Snapshot:
        # Compare with the original syntax containing only the intended change.
        # Resolving this reference also updates all aliases of an anchored target.
        root = self.documents[document].root
        expected = Resolver(candidate.text).resolve(structure.substitute(root, node, changed)).value
        return self._verify(candidate, expected, node, document)

    def change(
        self,
        path: tuple[Hashable, ...],
        document: int,
        value: Value,
        *,
        insert: bool,
        style: Style = "flow",
        indent: int | None = None,
    ) -> Snapshot:
        self.original.require_document()
        if not path:
            raise YAMLError("A collection entry needs a nonempty path")
        node, _ = self.original.walk(path[:-1], document)
        if node.kind not in ("map", "seq"):
            raise YAMLError("Expected a direct collection", self.text, node.start)
        # Mutate a private reference graph. This also updates aliases to the
        # parent and detects changes outside the intended subtree on reload.
        expected = Resolver(self.text).document(self.documents[document])
        collection = structure.parent(expected, path)
        key = structure.canonical(path[-1])
        if insert:
            step = indent or 2
            if style == "block" and not node.style and indent is None:
                parent = self.original.node(path[:-2], document=document) if len(path) > 1 else None
                step = layout.indent_step(self.text, node, parent)
            index, token = self.tokens.insert(collection, key, value, node, style, step)
            changes = layout.insert(self.text, node, index, token)
        else:
            index = structure.remove_entry(collection, key, node)
            stride = 2 if node.kind == "map" else 1
            targets = node.children[index * stride : (index + 1) * stride]
            structure.protect_aliases(self.documents[document].root, targets, self.text)
            changes = layout.remove(self.text, node, index)
        return self._verify(self._splice(changes), expected, node, document)

    def _verify(self, candidate: Snapshot, expected: Value, node: Node, document: int) -> Snapshot:
        actual = Resolver(candidate.text).document(candidate.documents[document])
        if len(self.documents) != len(candidate.documents) or not same(expected, actual):
            raise YAMLError("Edit would change other values", self.text, node.start)
        return candidate

    def set_many(
        self, changes: Iterable[tuple[Sequence[Hashable], Scalar]], *, document: int = 0
    ) -> Snapshot:
        """Replace distinct scalar targets in one document, or leave the stream unchanged."""
        edits: dict[int, _Edit] = {}
        for path, value in changes:
            parts = tuple(path)
            node, omitted_in = self.original.locate(parts, document)
            if node.start in edits:
                raise YAMLError("Repeated edit target", self.text, node.start)
            edits[node.start] = _Edit(parts, node, omitted_in, value)
        if not edits:
            return self.original

        candidate = self._splice([edits[pos] for pos in sorted(edits)])
        # Resolve the whole edited document to catch duplicate keys and dangling aliases.
        Resolver(candidate.text).document(candidate.documents[document])
        for edit in edits.values():
            changed, _ = candidate.locate(edit.path, document)
            actual = scalar(changed, candidate.text)
            if not same(edit.value, actual):
                raise YAMLError(
                    "Value conflicts with node tag or style", self.text, edit.node.start
                )
        return candidate
