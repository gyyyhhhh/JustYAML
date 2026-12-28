import pytest

from justyaml import YAMLError, events, load, load_all, parse


@pytest.mark.parametrize("lf", ["\n", "\r\n", "\r"])
def test_rewind_after_fold_and_marker(lf):
    text = "\ufeff---\na: one\n  two\nb: ['a\n  b']\nc: |-\n  tail\n...\n\ufeff---\nz: 9"
    raw = text.replace("\n", lf).encode("utf-16-le")
    tree = parse(raw)
    assert load_all(tree) == [{"a": "one two", "b": ["a b"], "c": "tail"}, {"z": 9}]
    assert list(events(tree)) == list(events(text))
    assert tree.render() == raw


def test_indented_empty_and_folded_value_positions():
    assert load("a: first\n  second\n\n# gap\nb:\nc: 2") == {"a": "first second", "b": None, "c": 2}


@pytest.mark.parametrize(
    "key", ["port", "foo.bar-2", "a" * 1024], ids=["ascii", "punctuation", "limit"]
)
def test_inline_and_multiline_key_paths(key):
    text = f"head: 1\n{key}: 'snow 雪' # tail\nlast: one\n  continued\n"
    tree = parse(text)
    assert load(tree)[key] == "snow 雪"
    assert load(tree)["last"] == "one continued"
    tree.set((key,), 7)
    assert tree.render() == text.replace("'snow 雪'", "7")


def test_long_keys_and_colons_use_the_full_grammar():
    with pytest.raises(YAMLError, match="1024"):
        parse("a: b\n" + "z" * 1025 + ": value")
    assert load("a: x\nuri:path: v\nk: a#b") == {"a": "x", "uri:path": "v", "k": "a#b"}
