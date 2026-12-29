"""Parse YAML 1.2 into events, editable source trees or safe Python objects."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from .compat import CompatWarning
from .compat import warnings as compat_warnings
from .emitter import Stream, dump, parse
from .model import Document, DuplicateKeyError, LimitError, Node, YAMLError
from .parser import Parser
from .resolver import (
    DEFAULT_MAX_ALIAS_DEPTH,
    DEFAULT_MAX_NODES,
    AuditWarning,
    Resolver,
    Scalar,
    Value,
    warnings,
)
from .scanner import decode

__all__ = [
    "AuditWarning",
    "CompatWarning",
    "Document",
    "DuplicateKeyError",
    "LimitError",
    "Node",
    "Scalar",
    "Stream",
    "Value",
    "YAMLError",
    "audit",
    "audit_compat",
    "dump",
    "events",
    "iter_load",
    "load",
    "load_all",
    "parse",
]


def _documents(data: str | bytes | Stream) -> tuple[str, Iterable[Document]]:
    """Reuse a stream's current syntax, or parse raw input one document at a time."""
    if isinstance(data, Stream):
        return data.text, data.documents
    parser = Parser(decode(data))
    return parser.text, parser.documents()


def events(data: str | bytes | Stream) -> Iterator[str]:
    """Yield YAML test-suite event lines, without their terminating line breaks."""
    _, documents = _documents(data)
    yield "+STR"
    for doc in documents:
        yield from doc.events()
    yield "-STR"


def iter_load(
    data: str | bytes | Stream,
    *,
    strict_duplicate_keys: bool = True,
    max_nodes: int = DEFAULT_MAX_NODES,
    max_alias_depth: int = DEFAULT_MAX_ALIAS_DEPTH,
    preserve_floats: bool = False,
) -> Iterator[Value]:
    """Yield resolved documents in order. Anchors reset but budgets span the stream."""
    text, documents = _documents(data)
    resolver = Resolver(text, strict_duplicate_keys, max_nodes, max_alias_depth, preserve_floats)
    for doc in documents:
        yield resolver.document(doc)


def load_all(
    data: str | bytes | Stream,
    *,
    strict_duplicate_keys: bool = True,
    max_nodes: int = DEFAULT_MAX_NODES,
    max_alias_depth: int = DEFAULT_MAX_ALIAS_DEPTH,
    preserve_floats: bool = False,
) -> list[Value]:
    """Return all resolved documents, or raise on the first invalid document."""
    return list(
        iter_load(
            data,
            strict_duplicate_keys=strict_duplicate_keys,
            max_nodes=max_nodes,
            max_alias_depth=max_alias_depth,
            preserve_floats=preserve_floats,
        )
    )


def load(
    data: str | bytes | Stream,
    *,
    strict_duplicate_keys: bool = True,
    max_nodes: int = DEFAULT_MAX_NODES,
    max_alias_depth: int = DEFAULT_MAX_ALIAS_DEPTH,
    preserve_floats: bool = False,
) -> Value:
    """Load at most one document, or return None for an empty stream."""
    docs = iter_load(
        data,
        strict_duplicate_keys=strict_duplicate_keys,
        max_nodes=max_nodes,
        max_alias_depth=max_alias_depth,
        preserve_floats=preserve_floats,
    )
    first = next(docs, None)
    # Validate subsequent documents in order without holding on to their values.
    if sum(1 for _ in docs):
        raise YAMLError("Multiple documents, use load_all")
    return first


def audit(data: str | bytes | Stream) -> list[AuditWarning]:
    """Find unquoted scalars that YAML 1.1 may resolve as booleans."""
    text, documents = _documents(data)
    return list(warnings(documents, text))


def audit_compat(
    data: str | bytes | Stream, *, checks: Iterable[str] | None = None
) -> list[CompatWarning]:
    """Find YAML 1.1 constructs that change meaning under YAML 1.2 Core."""
    text, documents = _documents(data)
    return list(compat_warnings(documents, text, checks))
