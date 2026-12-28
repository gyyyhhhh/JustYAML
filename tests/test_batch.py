import math

import pytest

from justyaml import DuplicateKeyError, YAMLError, load, load_all, parse
from justyaml.parser import Parser


@pytest.mark.parametrize("codec", ["utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"])
def test_batch_in_source_order_preserves_bytes_and_old_nodes(codec):
    raw = (
        "\ufeff# first\r\nmode: off\n---\r\n"
        "ports: [80, 443]  # public\r"
        "city: &c 'Zürich'\r\ncopy: *c\n"
        "text: | # stay\r\n  old\r\n"
        "flags: {enabled, name: # keep\n  }\n"
        "? key # tail"
    )
    expected = (
        "\ufeff# first\r\nmode: off\n---\r\n"
        "ports: [1, 12345]  # public\r"
        "city: &c 'O''雪'\r\ncopy: *c\n"
        'text: "new\\nline" # stay\r\n'
        'flags: {enabled: true, name: "on" # keep\n  }\n'
        "? key # tail\r\n: null"
    )
    stream = parse(raw.encode(codec))
    originals = stream.documents
    changes = [
        (["key"], None),
        (["flags", "name"], "on"),
        (["ports", -1], 12345),
        (["city"], "O'雪"),
        (["text"], "new\nline"),
        (["ports", 0], 1),
        (["flags", "enabled"], True),
    ]
    stream.set_many(iter(changes), document=1)
    assert stream.render() == expected.encode(codec)
    assert load_all(stream) == load_all(expected)
    assert load_all(stream)[1]["copy"] == "O'雪"
    assert originals[1].root.children[1].children[0].value == "80"


@pytest.mark.parametrize(
    "last, error",
    [
        ((("missing",), "bad"), KeyError),
        ((("items", 2), "bad"), IndexError),
        ((("items",), 3), YAMLError),
        ((("copy",), 3), YAMLError),
        ((("typed",), 5), YAMLError),
        ((("items", 0), "again"), YAMLError),
        ((("items", -2), "again"), YAMLError),
        ((("typed",), "\udfff"), YAMLError),
    ],
)
def test_batch_does_not_commit_a_prefix(last, error):
    raw = "items: &a [one, two]\ncopy: *a\ntyped: !!str value"
    tree = parse(raw)
    snapshot = tree.documents
    with pytest.raises(error):
        tree.set_many([(("items", 0), "changed"), last])
    assert tree.documents is snapshot
    assert tree.render() == raw


def test_batch_detects_collisions_created_through_an_anchor():
    raw = "key: &k first\nitems: {*k : 1, second: 2}\ntail: 0"
    stream = parse(raw)
    with pytest.raises(DuplicateKeyError):
        stream.set_many([(("tail",), 9), (("key",), "second")])
    assert stream.render() == raw


def test_batch_skips_compound_and_alias_keys_when_indexing_scalar_paths():
    raw = "name: &k label\n[a, b]: keep\n*k : keep too\nplain: 1\n"
    tree = parse(raw)
    for key in [("a", "b"), "label"]:
        with pytest.raises(KeyError):
            tree.set_many([(("plain",), 2), ((key,), 3)])
        assert tree.render() == raw
    tree.set_many([(("plain",), 2), (("name",), "other")])
    assert load(tree) == {"name": "other", ("a", "b"): "keep", "other": "keep too", "plain": 2}


def test_batch_validates_only_the_edited_document_and_accepts_empty_paths():
    stream = parse("--- *missing\n--- scalar")
    stream.set_many([((), 4.0)], document=1)
    assert stream.render() == "--- *missing\n--- 4.0e0"
    stream = parse("[a, b]")
    stream.set_many([((0,), math.nan), ((1,), -0.0)])
    assert math.isnan(load(stream)[0])
    assert math.copysign(1, load(stream)[1]) == -1


def test_batch_reparses_once_and_empty_batch_is_a_noop(monkeypatch):
    stream = parse("".join(f"job{i}: x\r\n" for i in range(200)))
    parsed = []
    original = Parser.__init__

    def record(parser, text):
        parsed.append(text)
        original(parser, text)

    monkeypatch.setattr(Parser, "__init__", record)
    stream.set_many([])
    assert not parsed
    stream.set_many(((f"job{i}",), i) for i in reversed(range(200)))
    assert parsed == [stream.render()]
    assert load(stream) == {f"job{i}": i for i in range(200)}


def test_explicit_multiline_keys_and_following_scalar():
    stream = parse("? |-\r\n  first\r\n? |-\n  second\nthird: 3")
    stream.set_many([(("second",), 2), (("third",), 33), (("first",), 1)])
    assert stream.render() == "? |-\r\n  first\r\n: 1\r\n? |-\n  second\n: 2\nthird: 33"
