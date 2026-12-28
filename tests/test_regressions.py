"""Regressions for source spans, sequence paths and browser projection."""

from pathlib import Path
from runpy import run_path

import pytest

import justyaml

browser = run_path(str(Path(__file__).resolve().parents[1] / "web/compare.py"))


@pytest.mark.parametrize("header", ["|", "|-", "|+", ">", ">-", ">+"])
@pytest.mark.parametrize("end", ["\r\n", "\n", "\r", ""])
def test_blank_block_replacement(header, end):
    tail = "# boundary\nb: 2\n" if end else ""
    text = f"a: {header}  # original\r\n    \r\n  {end}{tail}"
    stream = justyaml.parse(text)
    stream.set(("a",), "hello")
    assert stream.render() == 'a: "hello"  # original' + end + tail
    assert justyaml.load(stream)["a"] == "hello"


def test_blank_block_between_values():
    tree = justyaml.parse("a: |\n    \nb: 2\n")
    tree.set_many([(("b",), 3), (("a",), "hello")])
    assert tree.render() == 'a: "hello"\nb: 3\n'


@pytest.mark.parametrize("index", [True, False])
def test_bool_is_a_key_but_never_a_sequence_index(index):
    text = "items: [[a], [b]]\ntrue: a\nfalse: b"
    tree = justyaml.parse(text)
    path = ("items", index, 0)
    for operation in (
        lambda: tree.set(path, 3),
        lambda: tree.set_many([((True,), "x"), (path, "bad")]),
        lambda: tree.add(path, 3),
        lambda: tree.remove(path),
        lambda: tree.add(path[:-1], 3),
        lambda: tree.remove(path[:-1]),
    ):
        with pytest.raises(TypeError, match="index"):
            operation()
        assert tree.render() == text
    tree.set((index,), 3)
    assert justyaml.load(tree)[index] == 3


def test_project_compound_keys_recursively():
    data = "[a, b]: 1\n{z: [true, 2], a: {b: 3}}: 4"
    assert browser["as_json"](justyaml.load(data)) == {
        '["a", "b"]': 1,
        '{"a": {"b": 3}, "z": [true, 2]}': 4,
    }
    with pytest.raises(ValueError, match="collide"):
        browser["as_json"]({("x",): 1, '["x"]': 2})
    with pytest.raises(ValueError, match="collide"):
        browser["as_json"]({frozenset({("1", 2), (1, 3)}): 0})


def test_project_compound_keys_within_limits():
    nested = ("leaf",)
    for _ in range(60):
        nested = frozenset({("key", nested)})
    for key in [nested, tuple(range(12000)), ("x" * 250000,)]:
        with pytest.raises(ValueError, match="too large"):
            browser["as_json"]({key: 0})


@pytest.mark.parametrize("length", [1, 128, 129])
@pytest.mark.parametrize("newline", ["\r\n", "\n", "\r"])
def test_short_plain_tokens_match_folding_and_event_boundaries(length, newline):
    value = "x" * length
    text = newline.join(
        [
            "jobs:",
            "  one: " + value,
            "  two: [" + value + ", {plain: false}]",
            "  three: " + value,
            "    continuation",
            "# comment",
            "four: " + value + "#suffix",
            "---",
            "next: done",
        ]
    )
    stream = justyaml.parse(text)
    assert stream.render() == text
    assert justyaml.load_all(stream) == [
        {
            "jobs": {
                "one": value,
                "two": [value, {"plain": False}],
                "three": value + " continuation",
            },
            "four": value + "#suffix",
        },
        {"next": "done"},
    ]
    for path in [("jobs", "one"), ("jobs", "two", 0)]:
        node = stream.node(path)
        assert stream.text[node.start : node.end] == value
    assert list(justyaml.events(stream)).count("=VAL :" + value) == 2


@pytest.mark.parametrize("gap", ["", "  ", "    ", "\t"])
def test_independent_comment_after_fast_scalar_is_trivia(gap):
    source = "cfg:\r\n  serial: item_1\r\n" + gap + "# note\r\n  value: true\rend: 1"
    tree = justyaml.parse(source, validate=True)
    assert tree.get(("cfg",)) == {"serial": "item_1", "value": True}
    tree.set(("cfg", "value"), False)
    assert tree.render() == source.replace("true", "false")
