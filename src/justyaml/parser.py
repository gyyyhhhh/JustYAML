"""Recursive descent over the YAML stream and its block collections."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Literal

from .block import block_scalar
from .flow import WORD_LIMIT, WORDS, FlowParser
from .model import Document, Node
from .scanner import BREAK, MAX_DEPTH, PREFIX, SPACE, Properties

# A restricted subset of single-line keys. Leave whitespace, properties,
# multi-line tokens and longer candidates to the full grammar.
SIMPLE_KEY = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,1023}(?=:(?:[ \t\n]|$))")

# A scalar followed by a sibling cannot fold into the next line. Only
# take this shortcut when the following indentation is unambiguous.
SIMPLE_LINE = re.compile(r" ([a-zA-Z0-9_][a-zA-Z0-9_./-]{0,127})\n( *)(?=[^ \t\n#\ufeff])")

# Accept only an unadorned entry whose next physical line is a sibling or
# dedent. The same length bounds apply as in SIMPLE_KEY and SIMPLE_LINE.
SIMPLE_ENTRY = re.compile(
    r"([A-Za-z0-9_][A-Za-z0-9_./-]{0,1023}): ([A-Za-z0-9_][A-Za-z0-9_./-]{0,127}|"
    + WORDS
    + r")\n( *)(?=[^ \t\n#\ufeff]|\Z)"
)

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
                self._tag_directive(words, handles)
            elif words[0] == "%":
                self.error("Empty directive name")
            self.i = end
            self.trivia()

    def _tag_directive(self, words: list[str], handles: set[str]) -> None:
        if (
            len(words) != 3
            or not re.fullmatch("!(?:[a-zA-Z0-9-]*!)?", words[1])
            or words[1] in handles
        ):
            self.error("Invalid or duplicate tag directive")
        handles.add(words[1])
        self.tags[words[1]] = self.uri(words[2])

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
            self.document_start = self.i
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
        self.document_end = self.i if end else None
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

    def _merge(self, outer: Properties | None, props: Properties) -> Properties:
        if outer is None:
            return props
        if (outer.anchor and props.anchor) or (outer.tag and props.tag):
            self.error("Repeated property before content")
        return Properties(outer.anchor or props.anchor, outer.tag or props.tag)

    def block(self, parent: int, context: Context, depth: int) -> Node:
        """Parse a block node. Properties on prior lines bind to the entire node."""
        self.count(depth)
        pos = self.i
        if (
            context == "item"
            and pos + 1 < self.length
            and self.text[pos] == " "
            and SIMPLE_KEY.match(self.text, pos + 1)
        ):
            self.i += 1
            return self.mapping(self.i - self.line, depth, self.i, None)
        if (
            context == "value"
            and pos + 1 < self.length
            and self.text[pos] == " "
            and self.text[pos + 1] not in " \t\n#&!-?"
        ):
            return self._inline_value(parent, depth, pos)
        return self._block_node(parent, context, depth)

    def _block_node(self, parent: int, context: Context, depth: int) -> Node:
        outer = props = None
        insert = self.i
        text = self.text
        while True:
            before = self.i
            self.trivia()
            start = self.i
            fresh = context == "root" or self.line > before
            indent = start - self.line
            sequence = start < self.length and text[start] == "-" and self.indicator("-")
            indentless = sequence and indent == parent and context in ("value", "explicit")
            if self.boundary() or (fresh and indent <= parent and not indentless):
                empty = Node("scalar", insert, insert, style=":")
                return self.decorate(empty, outer) if outer else empty
            if fresh and indent > parent and not self.indented(parent):
                self.error("Tab in indentation")
            if text[start] not in "&!":
                break
            props = self.properties()
            if self.peek() not in "\0\n#":
                break
            insert = start + len(text[start : self.i].rstrip(SPACE))
            outer = self._merge(outer, props)
            props = None

        compact = (fresh or context in ("item", "explicit")) and "\t" not in text[
            self.line if fresh else before : start
        ]
        node = self._block_content(
            parent, depth, start, props, sequence=sequence, indentless=indentless, compact=compact
        )
        return self.decorate(node, outer) if outer else node

    def _inline_value(self, parent: int, depth: int, pos: int) -> Node:
        # A simple line can consume the next sibling's indentation once.
        line = self.text[pos + 1] not in "'\"[{|>" and SIMPLE_LINE.match(self.text, pos)
        if line and line.end() - line.start(2) <= parent:
            self.i, self.line = line.end(), line.start(2)
            return Node("scalar", pos + 1, line.end(1), line[1], ":")
        self.i += 1
        return self._block_content(parent, depth, self.i)

    def _block_content(
        self,
        parent: int,
        depth: int,
        start: int,
        props: Properties | None = None,
        *,
        sequence: bool = False,
        indentless: bool = False,
        compact: bool = False,
    ) -> Node:
        """Properties on the same line may belong to the first key of a map."""
        indent = start - self.line
        c = self.text[self.i]
        if c in "|>":
            scalar = block_scalar(self, parent)
            return self.decorate(scalar, props) if props else scalar
        if compact and not props and SIMPLE_KEY.match(self.text, start):
            return self.mapping(indent, depth, start, None)
        key: Node | None = None
        if not sequence and not (c == "?" and self.indicator("?")):
            atom = self.atom(parent, depth, False)
            key = self.decorate(atom, props) if props else atom
            self.spaces()
            if not self.indicator(":"):
                self.finish_atom()
                return key
            self.check_key(start)
        if not compact or (props and key is None):
            self.error("Invalid block collection placement")
        return (
            self.sequence(indent, depth, indentless)
            if sequence
            else self.mapping(indent, depth, start, key)
        )

    def finish_atom(self) -> None:
        """A standalone block atom may be followed only by a separated comment."""
        if self.i == self.length:
            return
        c = self.text[self.i]
        if c == "#" and self.text[self.i - 1] not in SPACE:
            self.error("Invalid adjacent comment")
        if c not in "#\n":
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
        simple = SIMPLE_KEY.match(self.text, pos)
        if simple:
            self.i = simple.end()
            return Node("scalar", pos, self.i, simple[0], ":")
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
            # An implicit key consumes no extra block slot. Reserve room for
            # the value and its possible children or use the normal checks.
            if (
                first is None
                and depth + 1 < MAX_DEPTH
                and self.remaining > WORD_LIMIT
                and (line := SIMPLE_ENTRY.match(self.text, self.i))
                and (span := line.regs)[3][1] - span[3][0] <= indent
            ):
                self.remaining -= 1
                key = Node("scalar", self.i, span[1][1], line[1], ":")
                begin, end = span[2]
                value = (
                    self.words(begin, end)
                    if self.text[begin] == "["
                    else Node("scalar", begin, end, line[2], ":")
                )
                self.line, self.i = span[3]
            else:
                key, value = self._entry(indent, depth, first)
                first = None
            children.extend((key, value))
            if (
                self.boundary()
                or self.i - self.line != indent
                or (self.text[self.i] == "-" and self.indicator("-"))
            ):
                break
            if "\t" in self.text[self.line : self.i]:
                self.error("Tab in key indentation")
        return Node(
            "map", start, children[-1].end, children=tuple(children), entry_starts=tuple(starts)
        )

    def _entry(self, indent: int, depth: int, first: Node | None) -> tuple[Node, Node]:
        explicit = first is None and self.text[self.i] == "?" and self.indicator("?")
        if explicit:
            self.i += 1
            key = self.block(indent, "explicit", depth + 1)
            if self.column() != indent or not self.indicator(":"):
                return key, self.omitted_value(key)
        else:
            key = first or self._implicit_key(indent, depth)
            if not self.indicator(":"):
                self.error("Expected ':' after key")
        self.i += 1
        return key, self.block(indent, "explicit" if explicit else "value", depth + 1)
