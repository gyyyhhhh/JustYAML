"""Inline nodes, flow collections and the compact pair syntax of flow sequences."""

from __future__ import annotations

import re
from dataclasses import replace

from .model import Node
from .scanner import BREAK, FLOW, MAX_DEPTH, Properties, Scanner

# These tokens end immediately before a flow separator. All other spellings
# go through the general scalar scanner and separation checks.
_WORD = r"[a-zA-Z0-9_][a-zA-Z0-9_./-]{0,127}"
SIMPLE_ITEM = re.compile(_WORD + r"(?=[,\]}]|:[ \t\n,\[\]{}])")


# Bounded runs make the split and the regex's backtracking stack finite.
WORD_LIMIT = 2048
WORDS = r"\[" + _WORD + r"(?:, " + _WORD + r"){0," + str(WORD_LIMIT - 1) + r"}\]"
_SIMPLE_SEQUENCE = re.compile(WORDS)
_VALUE = _WORD + "|" + WORDS + r"|'[^'\n]{0,128}'"
_PAIR = re.compile(r"(" + _WORD + r"): (" + _VALUE + r")(?=[,}])")


class FlowParser(Scanner):
    def empty(self) -> Node:
        return Node("scalar", self.i, self.i, style=":")

    @staticmethod
    def omitted_value(key: Node) -> Node:
        return Node("scalar", key.end, key.end, style=":")

    def decorate(self, node: Node, props: Properties) -> Node:
        if node.kind == "alias":
            self.error("Alias cannot have properties")
        if (node.anchor and props.anchor) or (node.tag and props.tag):
            self.error("Repeated node property")
        return replace(node, anchor=node.anchor or props.anchor, tag=node.tag or props.tag)

    def atom(self, parent: int, depth: int, flow: bool) -> Node:
        c = self.text[self.i] if self.i < self.length else "\0"
        if c == "*":
            start = self.i
            name = self.name()
            return Node("alias", start, self.i, name)
        if c in "'\"":
            return self.quoted(parent)
        if c in "[{":
            return self.collection(parent, depth)
        if c == ":" and self.indicator(":", flow):
            return self.empty()
        if c in ",[]{}#&*!|>'\"%@\x60" or (c == "-" and self.indicator("-", flow)):
            self.error("Illegal start of plain scalar")
        return self.plain(parent, flow)

    def gap(self, parent: int) -> None:
        c = self.text[self.i] if self.i < self.length else "\0"
        if c == "#":
            self.error("Comment needs preceding separation")
        # Immediately after a token a document marker cannot start on this line.
        if c not in BREAK:
            return
        start = self.i
        self.trivia()
        if self.i == self.length or (
            self.text.find("\n", start, self.i) >= 0
            and (self.boundary() or not self.indented(parent))
        ):
            self.error("Unterminated or under-indented flow collection")

    def flow_item(self, parent: int, depth: int, *, value: bool = False) -> Node:
        self.count(depth)
        # An absent value belongs immediately after its colon or last
        # property. Leave any following comment and whitespace in place.
        insert = self.i
        if value:
            self.gap(parent)
        if self.text[self.i] not in "'\"[{" and (simple := SIMPLE_ITEM.match(self.text, self.i)):
            self.i = simple.end()
            return Node("scalar", simple.start(), self.i, simple[0], ":")
        if self.text[self.i] not in "&!":
            return self._flow_content(parent, depth, insert)
        props = Properties()
        while self.peek() in "&!":
            self.property(props)
            insert = self.i
            if self.peek() not in BREAK + FLOW:
                self.error("Expected space after node property")
            self.gap(parent)
        return self.decorate(self._flow_content(parent, depth, insert), props)

    def _flow_content(self, parent: int, depth: int, insert: int) -> Node:
        if self.text[self.i] in ",]}":
            return Node("scalar", insert, insert, style=":")
        if self.text[self.i] == "?" and self.indicator("?", True):
            self.error("Unexpected key indicator")
        node = self.atom(parent, depth, True)
        self.gap(parent)
        return node

    def flow_entry(self, parent: int, depth: int, seq: bool) -> tuple[Node, ...]:
        """A mapping stores alternating children. A sequence wraps each pair in a map."""
        start = self.i
        explicit = self.text[start] == "?" and self.indicator("?", True)
        if explicit:
            self.i += 1
            self.gap(parent)
        key = self.flow_item(parent, depth)
        if self.text[self.i] == ":":
            if (
                seq
                and not explicit
                and (self.i - start > 1024 or "\n" in self.text[start : self.i])
            ):
                self.error("Invalid implicit key in flow sequence")
            self.i += 1
            value = self.flow_item(parent, depth, value=True)
        elif seq and not explicit:
            return (key,)
        else:
            value = self.omitted_value(key)
        if seq:
            return (
                Node(
                    "map",
                    start,
                    value.end,
                    style="{}",
                    children=(key, value),
                    entry_starts=(start,),
                ),
            )
        return key, value

    def words(self, begin: int, end: int) -> Node:
        """Build a complete flat sequence using already-checked comma-space separators."""
        entries = []
        starts = []
        pos = begin + 1
        for word in self.text[pos : end - 1].split(", "):
            starts.append(pos)
            stop = pos + len(word)
            entries.append(Node("scalar", pos, stop, word, ":"))
            pos = stop + 2
        self.remaining -= len(entries)
        return Node(
            "seq", begin, end, style="[]", children=tuple(entries), entry_starts=tuple(starts)
        )

    def _simple_pair(self, entries: list[Node]) -> bool:
        match = _PAIR.match(self.text, self.i)
        if not match:
            return False
        _, (_, colon), (begin, end) = match.regs
        entries.append(Node("scalar", self.i, colon, match[1], ":"))
        if self.text[begin] == "[":
            value = self.words(begin, end)
        elif self.text[begin] == "'":
            value = Node("scalar", begin, end, self.text[begin + 1 : end - 1], "'")
        else:
            value = Node("scalar", begin, end, match[2], ":")
        entries.append(value)
        self.i = end
        self.remaining -= 2
        return True

    def collection(self, parent: int, depth: int) -> Node:
        begin = self.i
        seq = self.text[begin] == "["
        if (
            seq
            and depth < MAX_DEPTH
            and self.remaining >= WORD_LIMIT
            and (run := _SIMPLE_SEQUENCE.match(self.text, begin))
        ):
            self.i = run.end()
            return self.words(begin, self.i)
        return self._entries(parent, depth, begin, seq)

    def _entries(self, parent: int, depth: int, begin: int, seq: bool) -> Node:
        closing = "]" if seq else "}"
        self.i += 1
        self.gap(parent)
        entries: list[Node] = []
        starts: list[int] = []
        text = self.text
        while text[self.i] != closing:
            if text[self.i] in ",]}":
                self.error("Missing entry or mismatched closing delimiter")
            starts.append(self.i)
            if (
                seq
                or depth + 1 >= MAX_DEPTH
                or self.remaining < WORD_LIMIT + 2
                or not self._simple_pair(entries)
            ):
                entries.extend(self.flow_entry(parent, depth + 1, seq))
            if text[self.i] == closing:
                break
            if text[self.i] != ",":
                self.error("Expected comma between entries")
            self.i += 1
            self.gap(parent)
        self.i += 1
        return Node(
            "seq" if seq else "map",
            begin,
            self.i,
            style="[]" if seq else "{}",
            children=tuple(entries),
            entry_starts=tuple(starts),
        )
