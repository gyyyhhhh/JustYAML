"""Boundary and budget checks shared by accelerated and general productions."""

import pytest

import justyaml
from justyaml.flow import WORD_LIMIT
from justyaml.parser import Parser


@pytest.mark.parametrize("count", [1, 2, WORD_LIMIT, WORD_LIMIT + 1])
def test_flat_words_have_exact_spans(count):
    text = "items: [" + ", ".join(str(i) for i in range(count)) + "]\nmore: 1\n"
    tree = justyaml.parse(text)
    node = tree.node(("items",))
    assert tree.get(("items",)) == list(range(count))
    assert node.entry_starts == tuple(c.start for c in node.children)
    assert all(text[c.start : c.end] == str(i) for i, c in enumerate(node.children))
    tree.set(("items", -1), False)
    assert tree.get(("items", -1)) is False


@pytest.mark.parametrize(
    "text,nodes,offset",
    [
        ("a: b\nc: d\n", 2, 7),
        ("[1, 2, 3]", 3, 7),
        ("{a: b, c: d}", 4, 9),
        ("{a: b, c: d}", 3, 7),
        ("a: [foo, bar]\n", 3, 9),
    ],
)
def test_syntax_limits_report_the_original_offset(text, nodes, offset):
    parser = Parser(text)
    parser.remaining = nodes
    with pytest.raises(justyaml.LimitError) as exc:
        list(parser.documents())
    assert exc.value.offset == offset


@pytest.mark.parametrize("text,offset", [("k: v\n", 3), ("[a, b]", 4), ("{a: b}", 4)])
def test_last_scalar_is_still_charged(text, offset):
    with pytest.raises(justyaml.LimitError) as exc:
        justyaml.load(text, max_nodes=2)
    assert exc.value.offset == offset


def test_anchors_and_tags_keep_their_general_grammar():
    source = "items: &v [1, 2, 3]\nname: !!str 1\ncopy: *v\nfold: a\n  b\n"
    obj = justyaml.load(source)
    assert obj["items"] is obj["copy"]
    assert obj["name"] == "1" and obj["fold"] == "a b"
    with pytest.raises(justyaml.DuplicateKeyError):
        justyaml.load("{a: 1, a: 1}")
    assert justyaml.load("{a: 1, a: 2}", strict_duplicate_keys=False) == {"a": 2}


def test_simple_pairs_share_scalar_and_sequence_coordinates():
    tree = justyaml.parse("job: {city: 'Zürich', mode: on, tags: [build, test], other: 'can''t'}\n")
    assert tree.get(("job",)) == {
        "city": "Zürich",
        "mode": "on",
        "tags": ["build", "test"],
        "other": "can't",
    }
    tree.set_many([(("job", "city"), "Paris"), (("job", "tags", 1), "ship")])
    assert tree.render() == "job: {city: 'Paris', mode: on, tags: [build, ship], other: 'can''t'}\n"
