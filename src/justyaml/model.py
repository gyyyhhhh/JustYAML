"""Source coordinates, concrete syntax and YAML test-suite events."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

Kind = Literal["scalar", "alias", "seq", "map"]


class YAMLError(ValueError):
    """An invalid document, unsupported conversion or resource limit."""

    def __init__(self, message: str, source: str = "", offset: int = 0) -> None:
        self.line = source.count("\n", 0, offset) + 1
        self.column = offset - source.rfind("\n", 0, offset)
        super().__init__(f"{message} at line {self.line}, column {self.column}")


class DuplicateKeyError(YAMLError):
    """A key already exists in the current mapping."""


class LimitError(YAMLError):
    """Resolving this document would exceed a resource limit."""


_ESCAPES = str.maketrans(
    {"\\": "\\\\", "\n": "\\n", "\t": "\\t", "\r": "\\r", "\0": "\\0", "\b": "\\b"}
)


@dataclass(frozen=True, slots=True)
class Node:
    """Offsets delimit the token in LF-normalized text, excluding node properties.

    Mapping children alternate between keys and values. Scalar style ':' is plain.
    A block collection has an empty style. Flow styles are '[]' and '{}'.
    """

    kind: Kind
    start: int
    end: int
    value: str = ""
    style: str = ""
    children: tuple[Node, ...] = ()
    anchor: str = ""
    tag: str = ""

    def events(self) -> Iterator[str]:
        props = f" &{self.anchor}" if self.anchor else ""
        if self.tag:
            props += f" <{self.tag}>"
        if self.kind == "scalar":
            yield f"=VAL{props} {self.style}{self.value.translate(_ESCAPES)}"
        elif self.kind == "alias":
            yield f"=ALI *{self.value}"
        else:
            label = self.kind.upper()
            yield "+" + label + (" " + self.style if self.style else "") + props
            for child in self.children:
                yield from child.events()
            yield "-" + label


@dataclass(frozen=True, slots=True)
class Document:
    root: Node
    explicit_start: bool
    explicit_end: bool

    def events(self) -> Iterator[str]:
        yield "+DOC ---" if self.explicit_start else "+DOC"
        yield from self.root.events()
        yield "-DOC ..." if self.explicit_end else "-DOC"
