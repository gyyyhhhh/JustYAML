import math

import pytest

from justyaml import LimitError, YAMLError, dump, emitter, load, parse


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


@pytest.mark.parametrize("codec", ["utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"])
@pytest.mark.parametrize("prefix", ["", "\ufeff"])
def test_edit_preserves_encoding(codec, prefix):
    original = prefix + "title: '春 🌸'\r\nqty: 2 # keep\n"
    raw = original.encode(codec)
    assert load(raw) == {"title": "春 🌸", "qty": 2}
    tree = parse(raw)
    assert tree.render() == raw
    tree.set(("title",), "夏")
    assert tree.render() == original.replace("春 🌸", "夏").encode(codec)


def test_set_empty_anchored_scalar():
    tree = parse("x: &a  # keep\ny: *a")
    tree.set(("x",), "new")
    assert tree.render() == "x: &a new  # keep\ny: *a"
    assert load(tree.render()) == {"x": "new", "y": "new"}


def test_set_key_without_colon():
    tree = parse("flags: {alpha, beta: 9}\r\ngroup:\r\n  ? key # keep\r\n  other: 7")
    tree.set(("flags", "alpha"), 1)
    tree.set(("group", "key"), True)
    assert tree.render() == (
        "flags: {alpha: 1, beta: 9}\r\ngroup:\r\n  ? key # keep\r\n  : true\r\n  other: 7"
    )
    tree = parse("? key")
    tree.set(("key",), 0)
    assert tree.render() == "? key\n: 0"
    tree = parse("? |-\n  line 1\n  line 2\nnext: 4")
    tree.set(("line 1\nline 2",), 42)
    assert tree.render() == "? |-\n  line 1\n  line 2\n: 42\nnext: 4"


def test_block_edit_preserves_line_terminators():
    tree = parse("a: |\r\n  line\n\nb: >- # last\n  old")
    tree.set(("a",), "new")
    tree.set(("b",), "text")
    assert tree.render() == 'a: "new"\n\nb: "text" # last'


def test_float_edit_roundtrip():
    assert type(load(dump(1.0))) is float
    tree = parse("n: 3")
    tree.set(("n",), 1.0)
    assert type(load(tree.render())["n"]) is float
    tree.set(("n",), float("nan"))
    assert math.isnan(load(tree.render())["n"])


@pytest.mark.parametrize("prop", ["", " &v", " !!str", " &v !!str"])
def test_fill_flow_value_before_its_comment(prop):
    raw = f"options: {{key:{prop}  # keep with key\r\n  , other: 123}}"
    tree = parse(raw)
    tree.set(("options", "key"), "new")
    assert tree.render() == raw.replace("  #", " new  #")
    assert load(tree.render()) == {"options": {"key": "new", "other": 123}}


def test_empty_flow_pair_value_keeps_its_line():
    tree = parse("[a: # note\n  , b: 2]")
    tree.set((0, "a"), 3)
    assert tree.render() == "[a: 3 # note\n  , b: 2]"
    assert load(tree.render()) == [{"a": 3}, {"b": 2}]


@pytest.mark.parametrize("value", [["item"] * 6, {"a": [1, {}], "b": "a\nb"}, "\t\\\x00"])
def test_dump_size_counts_separators_escapes_and_final_lf(monkeypatch, value):
    expected = dump(value)
    monkeypatch.setattr(emitter, "MAX_SIZE", len(expected))
    assert dump(value) == expected
    monkeypatch.setattr(emitter, "MAX_SIZE", len(expected) - 1)
    with pytest.raises(LimitError, match="size"):
        dump(value)


def test_emit_stops_before_expanding_all_shared_values(monkeypatch):
    monkeypatch.setattr(emitter, "MAX_SIZE", 96)
    calls = []
    original = emitter.encode

    def counted(*args):
        calls.append(args[0])
        return original(*args)

    monkeypatch.setattr(emitter, "encode", counted)
    with pytest.raises(LimitError, match="size"):
        dump(["large value" * 3] * 12)
    assert 0 < len(calls) < 10
    calls.clear()
    with pytest.raises(LimitError, match="size"):
        dump(["large value"] * 1000)
    assert not calls
    with pytest.raises(LimitError, match="size"):
        dump("x" * 97)


def test_batch_too_large_to_render_is_atomic(monkeypatch):
    monkeypatch.setattr(emitter, "MAX_SIZE", 72)
    raw = b"items: [0, 1, 2, 3, 4]\r\n"
    tree = parse(raw)
    with pytest.raises(LimitError, match="size"):
        tree.set_many((("items", i), "x" * 40) for i in range(5))
    assert tree.render() == raw
    with pytest.raises(LimitError, match="size"):
        tree.add(("items", 2), "x" * 80)
    assert tree.render() == raw
