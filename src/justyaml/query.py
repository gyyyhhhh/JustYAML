"""Resolve just a selected subtree and the anchors it actually depends on."""

from __future__ import annotations

from .model import LimitError, Node, YAMLError
from .resolver import Resolved, Resolver, Value, scalar
from .scanner import MAX_DEPTH


def _bindings(root: Node) -> dict[int, Node]:
    """Bind each alias by position, before resolving any target out of order."""
    names: dict[str, Node] = {}
    targets: dict[int, Node] = {}
    pending = [root]
    while pending:
        node = pending.pop()
        if node.anchor:
            names[node.anchor] = node
        if node.kind == "alias" and node.value in names:
            targets[id(node)] = names[node.value]
        pending.extend(reversed(node.children))
    return targets


class _Selection(Resolver):
    def __init__(self, text: str, root: Node, preserve_floats: bool = False) -> None:
        super().__init__(text, preserve_floats=preserve_floats)
        self.root = root
        self.targets: dict[int, Node] | None = None
        self.memo: dict[int, Resolved | None] = {}
        self.level = 0

    def resolve(self, node: Node) -> Resolved:
        # A long chain of shallow anchor declarations may exceed the expansion
        # height before the recursive resolver has returned its first result.
        if self.level > MAX_DEPTH + self.max_alias_depth:
            raise LimitError("Expanded collection nesting exceeded", self.text, node.start)
        self.level += 1
        result = self._anchor(node) if node.anchor else super().resolve(node)
        self.level -= 1
        return result

    def _anchor(self, node: Node) -> Resolved:
        key = id(node)
        if key in self.memo:
            cached = self.memo[key]
            if cached is None:
                raise LimitError("Recursive alias", self.text, node.start)
            self.charge(cached.weight, node)
            return cached
        self.memo[key] = None
        result = super().resolve(node)
        self.memo[key] = result
        return result

    def _alias(self, node: Node) -> Resolved:
        if self.targets is None:
            self.targets = _bindings(self.root)
        target = self.targets.get(id(node))
        if target is None:
            raise YAMLError("Unknown alias", self.text, node.start)
        item = self.resolve(target)
        if item.depth >= self.max_alias_depth:
            raise LimitError("Alias depth exceeded", self.text, node.start)
        return Resolved(item.value, item.weight, item.depth + 1, item.height)


def read(text: str, root: Node, node: Node, *, preserve_floats: bool = False) -> Value:
    if node.kind == "scalar":
        return scalar(node, text, preserve_floats=preserve_floats)
    return _Selection(text, root, preserve_floats=preserve_floats).resolve(node).value


class NoDefault:
    """Distinguish an omitted fallback from an explicit null."""
