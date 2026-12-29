"""Bounded input and conversion helpers for the command line."""

from __future__ import annotations

import difflib
import io
import json
import math
import os
import stat
import sys
import tempfile
from collections.abc import Hashable
from pathlib import Path
from typing import cast

from . import LimitError, Stream, Value, dump, iter_load, load_all
from .scanner import MAX_SIZE
from .serialize import Multiline


def _files(folder: Path) -> list[str]:
    """Visit regular YAML files. Do not follow directory or file links."""
    result = []
    pending = [str(folder)]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for item in entries:
                if item.is_dir(follow_symlinks=False) and item.name.lower() != ".git":
                    # On Windows a junction is a directory even with follow_symlinks=False.
                    info = item.stat(follow_symlinks=False)
                    if getattr(info, "st_reparse_tag", 0) != getattr(
                        stat, "IO_REPARSE_TAG_MOUNT_POINT", -1
                    ):
                        pending.append(item.path)
                elif item.name.lower().endswith((".yaml", ".yml")) and item.is_file(
                    follow_symlinks=False
                ):
                    result.append(item.path)
    return result


def discover(paths: list[str], single: bool) -> list[str]:
    """Sort each directory lexically while respecting explicit argument order."""
    expanded = []
    for path in paths:
        if path != "-" and Path(path).is_dir():
            if single:
                raise ValueError("use one file or standard input for conversion")
            expanded.extend(sorted(_files(Path(path))))
        else:
            expanded.append(path)
    return expanded


def format_stream(data: bytes, indent: int, multiline: Multiline, sort_keys: bool) -> bytes:
    """Bound the complete UTF-8 stream before handing any output to stdout."""
    output = bytearray()
    for value in iter_load(data, preserve_floats=True):
        token = dump(
            value, style="block", indent=indent, multiline=multiline, sort_keys=sort_keys
        ).encode()
        if output:
            output.extend(b"---\n")
        if len(output) + len(token) > MAX_SIZE:
            raise LimitError("Output size limit exceeded")
        output.extend(token)
    return bytes(output)


def read(path: str) -> bytes:
    if path == "-":
        return sys.stdin.buffer.read(MAX_SIZE + 1)
    with open(path, "rb") as handle:
        return handle.read(MAX_SIZE + 1)


def _atomic(path: Path, before: bytes, after: bytes) -> None:
    mode = path.lstat().st_mode
    if not stat.S_ISREG(mode):
        raise OSError("In-place editing requires a regular file and refuses symbolic links")
    fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=".justyaml-")
    temporary = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(after)
            handle.flush()
            os.fsync(handle.fileno())
        if read(str(path)) != before:
            raise OSError("Input changed during the edit")
        os.chmod(temporary, stat.S_IMODE(mode))
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _diff(before: str, after: str, name: str) -> bytes:
    # The parser normalized CR and CRLF already. Unicode line separators
    # inside scalar text are data, not extra lines in a unified diff.
    left = io.StringIO(before.removeprefix("\ufeff")).readlines()
    right = io.StringIO(after.removeprefix("\ufeff")).readlines()
    lines = difflib.unified_diff(left, right, fromfile=name, tofile=name)
    parts = []
    for line in lines:
        parts.append(line)
        if not line.endswith("\n"):
            parts.append("\n\\ No newline at end of file\n")
    return "".join(parts).encode()


def quote(tree: Stream, raw: bytes, name: str, in_place: bool, diff: bool) -> int:
    before = tree.text
    changed = tree.quote_legacy_booleans()
    if diff:
        sys.stdout.buffer.write(_diff(before, tree.text, name))
        return int(bool(changed))
    if in_place:
        if changed:
            _atomic(Path(name), raw, cast(bytes, tree.render()))
    else:
        sys.stdout.buffer.write(cast(bytes, tree.render()))
    return 0


def _key(key: Hashable) -> str:
    if isinstance(key, str):
        return key
    if isinstance(key, (tuple, frozenset)):
        raise TypeError("JSON requires scalar mapping keys")
    return json.dumps(key, allow_nan=False)


def _project(value: Value) -> object:
    if isinstance(value, dict):
        result: dict[str, object] = {}
        for key, item in value.items():
            name = _key(key)
            if name in result:
                raise ValueError("Keys collide in JSON")
            result[name] = _project(item)
        return result
    if isinstance(value, list):
        return [_project(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("JSON cannot represent non-finite numbers")
    return value


def to_json(raw: bytes) -> bytes:
    """Buffer one complete result and count repeated strings reached through aliases."""
    values = load_all(raw, preserve_floats=True)
    value = _project(values[0] if len(values) == 1 else values)
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False)
    out = bytearray()
    for chunk in encoder.iterencode(value):
        out.extend(chunk.encode())
        if len(out) >= MAX_SIZE:
            raise LimitError("JSON output size limit exceeded")
    return bytes(out) + b"\n"
