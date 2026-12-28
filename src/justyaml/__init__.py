"""Parse YAML 1.2 into events, editable source trees or safe Python objects."""

from __future__ import annotations

from collections.abc import Iterator

from .emitter import Stream, dump, parse
from .model import Document, DuplicateKeyError, LimitError, Node, YAMLError
from .parser import Parser
from .resolver import AuditWarning, Resolver, Scalar, Value, warnings
from .scanner import decode

__all__ = [
    "AuditWarning",
    "Document",
    "DuplicateKeyError",
    "LimitError",
    "Node",
    "Scalar",
    "Stream",
    "Value",
    "YAMLError",
    "audit",
    "dump",
    "events",
    "load",
    "load_all",
    "parse",
]


def events(data: str | bytes) -> Iterator[str]:
    """Yield YAML test-suite event lines, without their terminating line breaks."""
    parser = Parser(decode(data))
    yield "+STR"
    for doc in parser.documents():
        yield from doc.events()
    yield "-STR"


def load_all(
    data: str | bytes,
    *,
    strict_duplicate_keys: bool = True,
    max_nodes: int = 100_000,
    max_alias_depth: int = 32,
    preserve_floats: bool = False,
) -> list[Value]:
    """Load a stream. Anchors are confined to each document. Budgets span the stream."""
    parser = Parser(decode(data))
    resolver = Resolver(
        parser.text, strict_duplicate_keys, max_nodes, max_alias_depth, preserve_floats
    )
    result = []
    for doc in parser.documents():
        resolver.anchors.clear()
        result.append(resolver.resolve(doc.root).value)
    return result


def load(
    data: str | bytes,
    *,
    strict_duplicate_keys: bool = True,
    max_nodes: int = 100_000,
    max_alias_depth: int = 32,
    preserve_floats: bool = False,
) -> Value:
    """Load at most one document, or return None for an empty stream."""
    docs = load_all(
        data,
        strict_duplicate_keys=strict_duplicate_keys,
        max_nodes=max_nodes,
        max_alias_depth=max_alias_depth,
        preserve_floats=preserve_floats,
    )
    if len(docs) > 1:
        raise YAMLError("Multiple documents, use load_all")
    return docs[0] if docs else None


def audit(data: str | bytes) -> list[AuditWarning]:
    """Find unquoted scalars that YAML 1.1 may resolve as booleans."""
    parser = Parser(decode(data))
    return [item for doc in parser.documents() for item in warnings(doc.root, parser.text)]
