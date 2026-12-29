"""YAML 1.1 compatibility findings for YAML 1.2 source text."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from .model import Document, Node
from .resolver import LEGACY

# Recognize source spellings without constructing numbers or calendar objects.
_OCTAL = re.compile(r"[-+]?0[0-7_]+")
_SEXAGESIMAL = re.compile(
    r"[-+]?(?:[1-9][0-9_]*(?::[0-5]?[0-9])+|[0-9][0-9_]*(?::[0-5]?[0-9])+\.[0-9_]*)"
)
_DATE = re.compile(
    r"[0-9]{4}-(?:[0-9]{2}-[0-9]{2}|[0-9]{1,2}-[0-9]{1,2}(?:[Tt]|[ \t]+)"
    r"[0-9]{1,2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]*)?(?:[ \t]*(?:Z|[-+][0-9]{1,2}(?::[0-9]{2})?))?)"
)
_RULES = {
    "legacy_boolean": (LEGACY, "YAML 1.1 may resolve this word as a boolean"),
    "legacy_octal": (_OCTAL, "YAML 1.1 may read this leading-zero integer as octal"),
    "sexagesimal": (_SEXAGESIMAL, "YAML 1.1 may read this value as a base-60 number"),
    "implicit_timestamp": (_DATE, "YAML 1.1 may construct a date or timestamp"),
    "merge_key": (re.compile("<<"), "YAML 1.1 loaders may merge mappings at this key"),
}


@dataclass(frozen=True, slots=True)
class CompatWarning:
    kind: str
    value: str
    line: int
    column: int
    detail: str


def _plain(node: Node, key: bool = False) -> Iterator[tuple[Node, bool]]:
    if node.style == ":" and not node.tag:
        yield node, key
    for index, child in enumerate(node.children):
        yield from _plain(child, node.kind == "map" and index % 2 == 0)


def _selected(checks: Iterable[str] | None) -> list[tuple[str, re.Pattern[str], str]]:
    selected = {checks} if isinstance(checks, str) else set(_RULES if checks is None else checks)
    unknown = selected - _RULES.keys()
    if unknown:
        raise ValueError(f"Unknown compatibility checks: {', '.join(sorted(unknown))}")
    return [
        (name, pattern, detail) for name, (pattern, detail) in _RULES.items() if name in selected
    ]


def warnings(
    documents: Iterable[Document], text: str, checks: Iterable[str] | None = None
) -> Iterator[CompatWarning]:
    rules = _selected(checks)
    # Keep a cursor instead of counting lines from the beginning for every scalar.
    line = 1
    start = previous = 0
    for document in documents:
        for node, key in _plain(document.root):
            for kind, pattern, detail in rules:
                if (key or kind != "merge_key") and pattern.fullmatch(node.value):
                    breaks = text.count("\n", previous, node.start)
                    if breaks:
                        line += breaks
                        start = text.rfind("\n", previous, node.start) + 1
                    column = (
                        node.start - start + 1 - int(text.startswith("\ufeff", start, node.start))
                    )
                    yield CompatWarning(kind, node.value, line, column, detail)
                    previous = node.start
                    break
