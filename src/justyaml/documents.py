"""Document edits use parser boundaries and validate the entire proposed stream."""

from __future__ import annotations

from . import layout, structure
from .model import YAMLError
from .resolver import Resolver, Value
from .snapshot import Snapshot


def _values(snapshot: Snapshot) -> list[Value]:
    resolver = Resolver(snapshot.text)
    return [resolver.document(doc) for doc in snapshot.documents]


def _verified(original: Snapshot, raw: str, expected: list[Value], limit: int) -> Snapshot:
    candidate = original.candidate(raw, limit)
    if not structure.same(expected, _values(candidate)):
        raise YAMLError("Document edit would change other values")
    return candidate


def append(original: Snapshot, value: Value, token: str, limit: int) -> Snapshot:
    structure.check_edit_value(value)
    source = original.source
    raw = source.raw
    newline = source.newline_at(len(raw))
    if raw and raw != "\ufeff" and not raw.endswith(("\r", "\n")):
        raw += newline
    if original.documents:
        raw += "---" + newline
    expected = _values(original)
    expected.append(value)
    return _verified(original, raw + token.replace("\n", newline), expected, limit)


def _keep_end(original: Snapshot, index: int) -> bool:
    """A following implicit document or directive may depend on this separator."""
    return (
        0 < index < len(original.documents) - 1
        and not original.documents[index - 1].explicit_end
        and (
            not original.documents[index + 1].explicit_start
            or original.text.startswith("%", original.bounds[index + 1][0])
        )
    )


def _cut(original: Snapshot, index: int) -> tuple[str, str, str, str]:
    """Separate the stream prefix, intervening trivia, end marker and suffix."""
    target = original.documents[index]
    start, marker = original.bounds[index]
    text = original.text
    # Retain the file BOM, but remove a later BOM with its own document.
    left = max(text.rfind("\n", 0, start) + 1, int(text.startswith("\ufeff")))
    right = layout.after_line(text, target.root.end)
    stop = right if marker is None else layout.after_line(text, marker + 3)
    begin, end, mark, tail = original.source.offsets((left, right, marker or right, stop))
    raw = original.source.raw
    return raw[:begin], raw[end:mark], raw[mark:tail], raw[tail:]


def _join(original: Snapshot, index: int) -> str:
    prefix, gap, marker, suffix = _cut(original, index)
    if prefix == "\ufeff" and (gap or suffix).startswith("\ufeff"):
        prefix = ""
    if not _keep_end(original, index):
        marker = ""
    if index and _exposed_block(original, index, gap or marker or suffix):
        # A now-adjacent blank line (or a comment at column zero) can become
        # content of the preceding scalar. Close it before the preserved gap.
        boundary = marker or "..." + original.source.newline_at(len(prefix))
        return prefix + boundary + gap + suffix
    return prefix + gap + marker + suffix


def _exposed_block(original: Snapshot, index: int, following: str) -> bool:
    previous = original.documents[index - 1].root
    return (
        bool(following)
        and not following.startswith(("---", "..."))
        and previous.end == original.bounds[index][0]
        and layout.ends_in_block(previous)
    )


def remove(original: Snapshot, document: int, limit: int) -> Snapshot:
    original.require_document()
    index = range(len(original.documents))[document]
    raw = original.detectable(_join(original, index))
    expected = _values(original)
    del expected[index]
    return _verified(original, raw, expected, limit)
