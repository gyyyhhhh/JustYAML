import pytest

import justyaml
from justyaml import emitter


def test_size_after_encoding_includes_unchanged_suffix(monkeypatch):
    raw = "\ufeffx: a\r\n".encode("utf-16-be")
    tree = justyaml.parse(raw)
    monkeypatch.setattr(emitter, "MAX_SIZE", len(raw))
    with pytest.raises(justyaml.LimitError, match="Input size"):
        tree.set(("x",), "ab")
    assert tree.render() == raw


def test_error_offset_is_in_normalized_source():
    with pytest.raises(justyaml.DuplicateKeyError) as caught:
        justyaml.load("\ufeffx: 1\r\nx: 2")
    assert (caught.value.reason, caught.value.offset) == ("Duplicate mapping key", 6)
    assert str(caught.value) == "Duplicate mapping key at line 2, column 1"
