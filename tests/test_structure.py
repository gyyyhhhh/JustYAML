"""Structural changes must touch only the selected entry and its separators."""

import math

import pytest

import justyaml as yaml


@pytest.mark.parametrize("codec", ["utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"])
@pytest.mark.parametrize("ending", ["\n", "\r", "\r\n", ""])
def test_extend_nested_block_and_round_trip(codec, ending):
    raw = (
        "\ufeff# keep\r\n---\nsteps:\r\n  - run: first  # line\r\n    env: &e {A: 1}\r\n  - run: last"
        + ending
    )
    tree = yaml.parse(raw.encode(codec))
    old = tree.documents
    tree.add(("steps", 0, "name"), "NO")
    tree.add(("steps", 1), {"name": "new", "run": "echo 雪"})
    tree.add(("steps", 3), False)
    tree.add(("enabled",), True)
    newline = ending or "\r\n"
    expected = (
        raw.replace(
            "  - run: last", '    name: "NO"\r\n  - {name: new, run: "echo 雪"}\r\n  - run: last'
        )
        + ("" if ending else newline)
        + "  - false"
        + newline
        + "enabled: true"
        + ending
    )
    assert tree.render() == expected.encode(codec)
    assert yaml.load(tree)["steps"][1]["run"] == "echo 雪"
    assert old[0].root.children[1].children[-1].children[-1].value == "last"
    tree.remove(("enabled",))
    tree.remove(("steps", -1))
    tree.remove(("steps", 1))
    tree.remove(("steps", 0, "name"))
    assert tree.render() == raw.encode(codec)


@pytest.mark.parametrize(
    "raw, path, value, expected",
    [
        ("{}", ("on",), "yes", '{"on": "yes"}'),
        ("{ }", (0,), [1, 2], "{ 0: [1, 2]}"),
        ("[a, b]", (0,), 1, "[1, a, b]"),
        ("[a, b]", (1,), 1, "[a, 1, b]"),
        ("[a, b, ]", (2,), 1, "[a, b, 1, ]"),
        ("{a: 3,}", ("b",), None, "{a: 3, b: null,}"),
        ("{a, b: 2}", ("x",), True, "{a, b: 2, x: true}"),
        ("[k: v, x]", (0, "new"), "str", "[{k: v, new: str}, x]"),
        ("a: 1  # hello", ("b",), 2, "a: 1  # hello\nb: 2"),
        ("# top\n- one\n# tail\n", (1,), "two", "# top\n- one\n- two\n# tail\n"),
        ("- first\n- last", (0,), "zero", "- zero\n- first\n- last"),
        ("a: |\n  line\nb: 1", ("c",), 5, "a: |\n  line\nb: 1\nc: 5"),
        ("a: |-\r\n  x\r\n# next", ("new",), True, "a: |-\r\n  x\r\nnew: true\r\n# next"),
        ("a: |\n  text", ("b",), 2, "b: 2\na: |\n  text"),
        ("- a: 1\n- b: 2\n", (0, "z"), 3, "- a: 1\n  z: 3\n- b: 2\n"),
        ("items:\n- a\nother: 1\n", ("items", 1), 2, "items:\n- a\n- 2\nother: 1\n"),
    ],
)
def test_add_preserves_surroundings(raw, path, value, expected):
    tree = yaml.parse(raw)
    tree.add(path, value)
    assert tree.render() == expected
    assert yaml.load(tree) == yaml.load(expected)


@pytest.mark.parametrize(
    "raw, path, expected",
    [
        ("{one: 1, two: 2}", ("one",), "{two: 2}"),
        ("{one: 1, two: 2}", ("two",), "{one: 1}"),
        ("[a, b, c]", (1,), "[a, c]"),
        ("[a, # first, keep\n  b]", (1,), "[a # first, keep\n  ]"),
        ("[a # skip , here\n , b, c]", (0,), "[ # skip , here\n b, c]"),
        ("[a, b,]", (1,), "[a,]"),
        ("[x,]", (0,), "[]"),
        ("{a: 2}", ("a",), "{}"),
        ("[k: v, x]", (0, "k"), "[{}, x]"),
        ("a: 1\nb: 2\n", ("a",), "b: 2\n"),
        ("\ufeffa: 1\r\n# keep\r\nb: 2", ("a",), "\ufeff# keep\r\nb: 2"),
        ("entries:\n  - hello\n  - world\nend: 1", ("entries", 0), "entries:\n  - world\nend: 1"),
        ("a: 1\n", ("a",), "{}\n"),
        ("servers:\n  - host: a\n    port: 2\n", ("servers", 0, "host"), "servers:\n  - port: 2\n"),
        ("- a: old # gone\n  # next\n  b: 2\n", (0, "a"), "- \n  # next\n  b: 2\n"),
        ("a: 1  # keep\nb: # gone\n", ("b",), "a: 1  # keep\n"),
        ("a: |\n  line\nb: 2\n", ("a",), "b: 2\n"),
        ("a: |\n  line\n", ("a",), "{}\n"),
        ("? key\n: value\nother: 7", ("key",), "other: 7"),
        ("# top\n- x\n", (0,), "# top\n[]\n"),
        ("a:\n- item\nb: 1", ("a", 0), "a:\n  []\nb: 1"),
        ("a: 1\r\nb: 2", ("b",), "a: 1"),
    ],
)
def test_remove_preserves_surroundings(raw, path, expected):
    tree = yaml.parse(raw)
    tree.remove(path)
    assert tree.render() == expected
    assert yaml.load(tree) == yaml.load(expected)


def test_anchored_collection_multiple_documents_and_undo():
    text = "first: true\n---\nmain: &m\n  a: 1\ncopy: *m\n"
    tree = yaml.parse(text)
    tree.add(("main", "new"), 4.0, document=1)
    a, b = yaml.load_all(tree)
    assert a == {"first": True}
    assert b["main"] is b["copy"]
    assert type(b["copy"]["new"]) is float
    tree.remove(("main", "new"), document=-1)
    assert tree.render() == text


@pytest.mark.parametrize(
    "operation, path, args, error",
    [
        ("add", ("main", "a"), [42], yaml.DuplicateKeyError),
        ("add", ("missing", "a"), [42], KeyError),
        ("add", ("list", 4), [42], IndexError),
        ("add", ("list", "x"), [42], TypeError),
        ("add", ("list", -1), [42], IndexError),
        ("add", ("main", "b"), [object()], TypeError),
        ("add", ("main", ("nested",)), [2], TypeError),
        ("add", ("main", "a", "b"), [2], yaml.YAMLError),
        ("add", ("copy", "new"), [2], yaml.YAMLError),
        ("remove", ("main",), [], yaml.YAMLError),
        ("remove", ("copy", "a"), [], yaml.YAMLError),
        ("remove", ("missing",), [], KeyError),
        ("remove", ("list", -5), [], IndexError),
        ("remove", ("list", "bad"), [], TypeError),
        ("remove", (), [], yaml.YAMLError),
        ("add", (), [1], yaml.YAMLError),
    ],
)
def test_errors_are_atomic(operation, path, args, error):
    raw = "main: &a {a: 1}\ncopy: *a\nlist: [1, 2]"
    tree = yaml.parse(raw)
    old = tree.documents
    with pytest.raises(error):
        getattr(tree, operation)(path, *args)
    assert tree.documents is old
    assert tree.render() == raw


def test_rebinding_an_alias_is_not_an_acceptable_deletion():
    text = "first: &x 1\nnew: &x true\ncopy: *x"
    stream = yaml.parse(text)
    with pytest.raises(yaml.YAMLError, match="change other values"):
        stream.remove(("new",))
    assert stream.render() == text


def test_shadowed_anchors_and_removed_internal_references():
    stream = yaml.parse("a: &v [1]\nb: &v [1]\nc: *v\n")
    with pytest.raises(yaml.YAMLError, match="anchor"):
        stream.remove(("b",))
    stream.remove(("a",))
    assert stream.render() == "b: &v [1]\nc: *v\n"
    obj = yaml.load(stream)
    assert obj["b"] is obj["c"]
    stream = yaml.parse("gone: [&a x, *a]\nkeep: 1\n")
    stream.remove(("gone",))
    assert stream.render() == "keep: 1\n"


def test_append_rejects_a_change_to_the_last_block_scalar():
    text = "- value: |\r\n    no final newline"
    stream = yaml.parse(text)
    with pytest.raises(yaml.YAMLError, match="change other values"):
        stream.add((1,), "next")
    assert stream.render() == text
    stream.add((0,), "first")
    assert stream.render() == "- first\r\n" + text
    assert yaml.load(stream) == ["first", {"value": "no final newline"}]


def test_flow_append_then_remove_keeps_preexisting_separator_spacing():
    for text in ["{ one : two , three: four , }", "[1 , 2 \t, ]", "[first, next  , # note\n]"]:
        tree = yaml.parse(text)
        path = ("new",) if text.startswith("{") else (2,)
        tree.add(path, 3)
        tree.remove(path)
        assert tree.render() == text


def test_expanded_compact_pair_keeps_its_new_braces():
    tree = yaml.parse("[one: 1, two: 2]")
    tree.add((1, "new"), True)
    assert tree.render() == "[one: 1, {two: 2, new: true}]"
    tree.remove((1, "new"))
    assert tree.render() == "[one: 1, {two: 2}]"


def test_remove_nan_key_by_identity():
    tree = yaml.parse("{.nan: x, keep: 3}")
    key = next(iter(yaml.load(tree)))
    assert math.isnan(key)
    tree.remove((key,))
    assert tree.render() == "{keep: 3}"
