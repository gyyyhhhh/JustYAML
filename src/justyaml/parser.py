"""Recursive descent over the YAML stream and its block collections."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Literal

from .block import block_scalar
from .flow import FlowParser
from .model import Document, Node
from .scanner import BREAK, PREFIX, SPACE, Properties

Context = Literal["root", "marker", "item", "value", "explicit"]


class Parser(FlowParser):
    def directives(self) -> None:
        self.tags = {"!": "!", "!!": PREFIX}
        handles: set[str] = set()
        version = False
        while self.peek() == "%" and self.column() == 0:
            end = self.line_end()
            words = re.split(r"[ \t]+#", self.text[self.i : end], maxsplit=1)[0].split()
            if words[0] == "%YAML":
                if version or len(words) != 2 or not re.fullmatch(r"1\.[0-9]+", words[1]):
                    self.error("Invalid or duplicate YAML version")
                version = True
            elif words[0] == "%TAG":
                if (
                    len(words) != 3
                    or not re.fullmatch("!(?:[a-zA-Z0-9-]*!)?", words[1])
                    or words[1] in handles
                ):
                    self.error("Invalid or duplicate tag directive")
                handles.add(words[1])
                self.tags[words[1]] = self.uri(words[2])
            elif words[0] == "%":
                self.error("Empty directive name")
            self.i = end
            self.trivia()

    def documents(self) -> Iterator[Document]:
        self.trivia()
        need_marker = False
        while self.peek() != "\0":
            if self.peek() == "\ufeff":
                self.i += 1
                self.trivia()
                continue
            if self.marker("..."):
                self.i += 3
                self.end_line()
                need_marker = False
                continue
            doc = self._document(need_marker)
            need_marker = not doc.explicit_end
            yield doc

    def _document(self, need_marker: bool) -> Document:
        directives = self.peek() == "%" and self.column() == 0
        if need_marker and not self.marker("---"):
            self.error("Expected document boundary")
        self.directives()
        start = self.marker("---")
        if directives and not start:
            self.error("Expected --- after directives")
        if start:
            self.i += 3
        root = self.block(-1, "marker" if start else "root", 0)
        end = self.marker("...")
        if end:
            self.i += 3
            self.end_line()
        return Document(root, start, end)

    def properties(self) -> Properties:
        props = Properties()
        while self.peek() in "&!":
            self.property(props)
            if self.peek() not in BREAK:
                self.error("Expected separation after properties")
            self.spaces()
        return props

    def block(self, parent: int, context: Context, depth: int) -> Node:
        """Parse the node after a document marker, entry dash, key or colon."""
        self.count(depth)
        outer = Properties()
        insert = self.i
        while True:
            before = self.i
            self.trivia()
            line_start = self.line_start()
            fresh = context == "root" or line_start > before
            indent = self.i - line_start
            sequence = self.indicator("-")
            indentless = sequence and indent == parent and context in ("value", "explicit")
            if self.boundary() or (fresh and indent <= parent and not indentless):
                return self.decorate(Node("scalar", insert, insert, style=":"), outer)
            if fresh and indent > parent and not self.indented(parent):
                self.error("Tab in indentation")
            start = self.i
            props = self.properties()
            if self.peek() not in "\0\n#":
                break
            if (outer.anchor and props.anchor) or (outer.tag and props.tag):
                self.error("Repeated property before content")
            insert = start + len(self.text[start : self.i].rstrip(SPACE))
            outer = Properties(outer.anchor or props.anchor, outer.tag or props.tag)

        compact = (fresh or context in ("item", "explicit")) and "\t" not in self.text[
            line_start if fresh else before : start
        ]
        node = self._block_content(
            parent, depth, indent, start, sequence, indentless, compact, props
        )
        return self.decorate(node, outer)

    def _block_content(
        self,
        parent: int,
        depth: int,
        indent: int,
        start: int,
        sequence: bool,
        indentless: bool,
        compact: bool,
        props: Properties,
    ) -> Node:
        """Disambiguate an atom from the first key of a block mapping."""
        if self.peek() in "|>":
            scalar = block_scalar(self, parent)
            return self.decorate(scalar, props)
        key: Node | None = None
        if not sequence and not self.indicator("?"):
            key = self.decorate(self.atom(parent, depth, False), props)
            self.spaces()
            if not self.indicator(":"):
                self.finish_atom()
                return key
            self.check_key(start)
        if not compact or (props.any() and key is None):
            self.error("Invalid block collection placement")
        return (
            self.sequence(indent, depth, indentless)
            if sequence
            else self.mapping(indent, depth, start, key)
        )

    def finish_atom(self) -> None:
        """A standalone block atom may be followed only by a separated comment."""
        if self.peek() == "#" and self.text[self.i - 1] not in SPACE:
            self.error("Invalid adjacent comment")
        if self.peek() not in "#\n\0":
            self.error("Unexpected trailing content")
        self.trivia()

    def check_key(self, start: int) -> None:
        if self.i - start > 1024 or "\n" in self.text[start : self.i]:
            self.error("Implicit block keys must be on one line and at most 1024 characters")

    def sequence(self, indent: int, depth: int, indentless: bool) -> Node:
        start = self.i
        children: list[Node] = []
        starts = []
        while self.column() == indent and self.indicator("-"):
            starts.append(self.i)
            self.i += 1
            children.append(self.block(indent, "item", depth + 1))
        return Node(
            "seq",
            start,
            children[-1].end,
            children=tuple(children),
            entry_starts=tuple(starts),
            indentless=indentless,
        )

    def _implicit_key(self, indent: int, depth: int) -> Node:
        pos = self.i
        if self.text[pos] in "&!":
            props = self.properties()
            key = self.decorate(self.atom(indent, depth + 1, False), props)
        else:
            key = self.atom(indent, depth + 1, False)
        self.spaces()
        self.check_key(pos)
        return key

    def mapping(self, indent: int, depth: int, start: int, first: Node | None) -> Node:
        children: list[Node] = []
        starts = []
        while True:
            starts.append(self.i if children else start)
            explicit = first is None and self.indicator("?")
            if explicit:
                self.i += 1
                key = self.block(indent, "explicit", depth + 1)
                has_value = self.column() == indent and self.indicator(":")
            else:
                key = first or self._implicit_key(indent, depth)
                first = None
                if not self.indicator(":"):
                    self.error("Expected ':' after key")
                has_value = True
            if has_value:
                self.i += 1
                value = self.block(indent, "explicit" if explicit else "value", depth + 1)
            else:
                # A key-only entry has no colon. Keep the insertion point at the key.
                value = self.omitted_value(key)
            children.extend((key, value))
            if self.boundary() or self.column() != indent or self.indicator("-"):
                break
            if "\t" in self.text[self.line_start() : self.i]:
                self.error("Tab in key indentation")
        return Node(
            "map", start, children[-1].end, children=tuple(children), entry_starts=tuple(starts)
        )
