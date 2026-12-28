import math

import pytest

from justyaml import LimitError, YAMLError, dump, load, parse


def test_mixed_newlines_and_utf8():
    original = 'title: "雪" # title\r\ndeps: [raw, "é"] # tail\nend: 99'
    stream = parse(original.encode())
    stream.set(("deps", 1), 'λ "quoted"')
    stream.set(("end",), 11)
    expected = original.replace('"é"', '"λ \\"quoted\\""').replace("99", "11")
    assert stream.render() == expected.encode()


def test_blank_and_document_selection():
    stream = parse("a: # first\nb: keep\n---\nc: text")
    stream.set(("a",), 0)
    stream.set(("c",), "true", document=1)
    assert stream.render() == 'a: 0 # first\nb: keep\n---\nc: "true"'


def test_multiline_replacement():
    tree = parse("a: | # keep\n  multi\n  line\nb: |")
    tree.set(("a",), "two\nlines")
    tree.set(("b",), "tail")
    assert tree.render() == 'a: "two\\nlines" # keep\nb: "tail"'
    assert load(tree.render()) == {"a": "two\nlines", "b": "tail"}


def test_failed_edit_is_atomic():
    raw = "x: !!str 7\nitems: [a, b]\nother: &n val\ncopy: *n"
    stream = parse(raw)
    for path in [("missing",), ("x", 0), ("items", "a")]:
        with pytest.raises(KeyError):
            stream.set(path, 1)
    for path in [("x",), ("items",), ("copy",)]:
        with pytest.raises(YAMLError):
            stream.set(path, 3)
    assert stream.render() == raw
    stream.set(("other",), "new")
    assert load(stream.render())["copy"] == "new"


def test_emit_special_values():
    values = [math.inf, -math.inf, math.nan, 0, -3.5, False, "nil", "no", "null", "🙂", "\x7f"]
    after = load(dump(values))
    assert math.isnan(after[2])
    assert after[:2] + after[3:] == values[:2] + values[3:]
    with pytest.raises(TypeError):
        dump(object())
    with pytest.raises(YAMLError):
        dump("\ud800")
    cycle = []
    cycle.append(cycle)
    with pytest.raises(LimitError):
        dump(cycle)
    with pytest.raises(LimitError):
        dump(1 << 2400)
