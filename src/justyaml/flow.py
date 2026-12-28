"""Inline nodes, flow collections and the compact pair syntax of flow sequences."""

from __future__ import annotations

from dataclasses import replace

from .model import Node
from .scanner import BREAK, FLOW, Properties, Scanner


class FlowParser(Scanner):
    def empty(self) -> Node:
        return Node("scalar", self.i, self.i, style=":")

    @staticmethod
    def omitted_value(key: Node) -> Node:
        return Node("scalar", key.end, key.end, style=":")

    def decorate(self, node: Node, props: Properties) -> Node:
        if not props.any():
            return node
        if node.kind == "alias":
            self.error("Alias cannot have properties")
        if (node.anchor and props.anchor) or (node.tag and props.tag):
            self.error("Repeated node property")
        return replace(node, anchor=node.anchor or props.anchor, tag=node.tag or props.tag)

    def atom(self, parent: int, depth: int, flow: bool) -> Node:
        c = self.peek()
        if c == "*":
            start = self.i
            name = self.name()
            return Node("alias", start, self.i, name)
        if c in "'\"":
            return self.quoted(parent)
        if c in "[{":
            return self.collection(parent, depth)
        if self.indicator(":", flow):
            return self.empty()
        return self.plain(parent, flow)

    def gap(self, parent: int) -> None:
        if self.peek() == "#":
            self.error("Comment needs preceding separation")
        start = self.i
        self.trivia()
        if self.boundary() or ("\n" in self.text[start : self.i] and not self.indented(parent)):
            self.error("Unterminated or under-indented flow collection")

    def flow_item(self, parent: int, depth: int, *, value: bool = False) -> Node:
        self.count(depth)
        props = Properties()
        # An absent value belongs immediately after its colon or last
        # property. Leave any following comment and whitespace in place.
        insert = self.i
        if value:
            self.gap(parent)
        while self.peek() in "&!":
            self.property(props)
            insert = self.i
            if self.peek() not in BREAK + FLOW:
                self.error("Expected space after node property")
            self.gap(parent)
        if self.peek() in ",]}":
            return self.decorate(Node("scalar", insert, insert, style=":"), props)
        if self.indicator("?", True):
            self.error("Unexpected key indicator")
        node = self.atom(parent, depth, True)
        self.gap(parent)
        return self.decorate(node, props)

    def collection(self, parent: int, depth: int) -> Node:
        begin = self.i
        seq = self.peek() == "["
        closing = "]" if seq else "}"
        self.i += 1
        self.gap(parent)
        entries: list[Node] = []
        while self.peek() != closing:
            if self.peek() in ",]}":
                self.error("Missing entry or mismatched closing delimiter")
            start = self.i
            explicit = self.indicator("?", True)
            if explicit:
                self.i += 1
                self.gap(parent)
            key = self.flow_item(parent, depth + 1)
            paired = self.peek() == ":"
            if paired:
                if (
                    seq
                    and not explicit
                    and ("\n" in self.text[start : self.i] or self.i - start > 1024)
                ):
                    self.error("Invalid implicit key in flow sequence")
                self.i += 1
                value = self.flow_item(parent, depth + 1, value=True)
            else:
                value = self.omitted_value(key)
            if not seq:
                entries.extend((key, value))
            elif paired or explicit:
                entries.append(Node("map", start, value.end, style="{}", children=(key, value)))
            else:
                entries.append(key)
            if self.peek() == closing:
                break
            if self.peek() != ",":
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
        )
