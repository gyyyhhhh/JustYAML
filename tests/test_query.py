"""Selected reads must not validate unrelated data or cache mutable results."""

import pytest

import justyaml as yaml


def test_missing_is_distinct_from_null_and_invalid():
    tree = yaml.parse("a:\nb: [2.0]\ninvalid: !!int bad\ndangling: *oops")
    other = object()
    assert tree.exists(("a",)) and tree.get(("a",), other) is None
    assert tree.node(("b",)).style == "[]"
    assert type(tree.get(("b", -1))) is int
    assert tree.get(("b", 1), other) is other
    assert not tree.exists(("b", -2))
    assert not tree.exists((), document=1)
    with pytest.raises(KeyError):
        tree.get(("missing",))
    with pytest.raises(IndexError):
        tree.get(("b", 2))
    with pytest.raises(TypeError):
        tree.exists(("b", False))
    for path in [("invalid",), ("dangling",)]:
        assert tree.exists(path)
        with pytest.raises(yaml.YAMLError):
            tree.get(path, other)


def test_only_selected_anchors_are_resolved_by_position():
    tree = yaml.parse(
        "unrelated: &broken [*unknown]\n"
        "a: &slot [old]\n"
        "early: &refs [*slot, *slot]\n"
        "b: &slot new\n"
        "late: [*refs, *slot, *refs]\n"
        "---\n"
        "again: *slot\n"
    )
    assert tree.get(("early", 0)) == ["old"]
    a, b, c = tree.get(("late",))
    assert a is c and a[0] is a[1] and a == [["old"], ["old"]] and b == "new"
    a.clear()
    assert tree.get(("early",)) == [["old"], ["old"]]
    assert not tree.exists(("early", 0, 0))
    with pytest.raises(yaml.YAMLError, match="Unknown alias"):
        tree.get(("again",), document=-1)


def test_selected_reads_enforce_alias_limits():
    with pytest.raises(yaml.LimitError, match="Recursive"):
        yaml.parse("loop: &loop [*loop]").get(("loop",))
    rows = ["first: &a0 [v]"] + [f"v{i}: &a{i} [*a{i - 1}]" for i in range(1, 34)]
    tree = yaml.parse("\n".join(rows))
    assert tree.get(("v32",))
    with pytest.raises(yaml.LimitError, match="depth"):
        tree.get(("v33",))
    tall = "[" * 70 + "v" + "]" * 70
    stack = f"a: &a {tall}\nb: " + "[" * 70 + "*a" + "]" * 70
    with pytest.raises(yaml.LimitError, match="nesting"):
        yaml.parse(stack).get(("b",))
    rows = ["first: &a0 [v]"] + [f"v{i}: &a{i} [" + f"*a{i - 1}, " * 10 + "]" for i in range(1, 7)]
    with pytest.raises(yaml.LimitError, match="node limit"):
        yaml.parse("\n".join(rows)).get(("v6",))


def test_paths_follow_only_the_current_snapshot():
    tree = yaml.parse("a: &a 1\nb: *a\nc: {k: yes}")
    assert tree.get(()) == yaml.load(tree)
    before = tree.node(("a",))
    with tree.transaction() as draft:
        draft.set(("a",), 2)
        draft.remove(("c", "k"))
        assert draft.get(("b",)) == 2 and not draft.exists(("c", "k"))
        assert tree.get(("b",)) == 1 and tree.exists(("c", "k"))
    assert tree.get(("b",)) == 2
    assert before.value == "1" and tree.node(("a",)).value == "2"
    assert not tree.exists(("c", "k"))
