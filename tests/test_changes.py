"""Cross-type edits preserve surrounding source and fail atomically."""

import pytest

import justyaml as yaml


@pytest.mark.parametrize("codec", ["utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"])
def test_insert_block_and_rename_in_a_draft(codec):
    raw = "\ufeffjobs:\r\n  - name: first  # a\r\n  - name: last\n# boundary\rend: NO\n"
    data = raw.encode(codec)
    stream = yaml.parse(data)
    with stream.transaction() as draft:
        draft.add(("jobs", 1), {"name": "build", "ports": [80, 443]}, style="block")
        draft.add(("jobs", 0, "options"), {"flag": "on"}, style="block")
        draft.rename(("jobs", 1, "name"), "step")
        assert draft.render() == (
            '\ufeffjobs:\r\n  - name: first  # a\r\n    options:\r\n      flag: "on"\r\n'
            "  - step: build\r\n    ports:\r\n      - 80\r\n      - 443\r\n"
            "  - name: last\n# boundary\rend: NO\n"
        ).encode(codec)
        draft.remove(("jobs", 0, "options"))
        draft.remove(("jobs", 1))
        assert draft.render() == data
    assert stream.render() == data


@pytest.mark.parametrize(
    "raw,path,value,style,expected",
    [
        (
            "a: 1 # top\n# next\nb: 2",
            ("a",),
            {"p": [1]},
            "block",
            "a: # top\n  p:\n    - 1\n# next\nb: 2",
        ),
        ("a: | # hi\r\n  \r\nb: 1", ("a",), [1, 2], "block", "a: # hi\r\n  - 1\r\n  - 2\r\nb: 1"),
        ("x: # hi\nb: 1", ("x",), ["on"], "block", 'x: # hi\n  - "on"\nb: 1'),
        ("a:\n- 1\nb: 2", ("a",), {"x": 2}, "block", "a:\n  x: 2\nb: 2"),
        ("a:\n- 1\nb: 2", ("a",), 2, "flow", "a:\n  2\nb: 2"),
        ("x:\r\n  y: |\r\n    old\r\nb: 3", ("x",), 4, "flow", "x:\r\n  4\r\nb: 3"),
        ("--- v # note\n...", (), {"one": "on"}, "block", '--- # note\none: "on"\n...'),
        ("? k # note\nb: true", ("k",), [1, 2], "block", "? k # note\n:\n  - 1\n  - 2\nb: true"),
        ("{k, x: 2}", ("k",), {"a": [1]}, "block", "{k: {a: [1]}, x: 2}"),
        ("items: [[v]]", ("items", 0), {"a": "yes"}, "block", 'items: [{a: "yes"}]'),
        ("- text\n- last", (0,), {"a": [1]}, "block", "- a:\n    - 1\n- last"),
        ("- inner: |\n    v\n- tail", (0,), {"k": 0}, "block", "- k: 0\n- tail"),
        (
            "key: &h\n  a: |\n    old\nref: *h\n",
            ("key",),
            [2],
            "block",
            "key: &h\n  - 2\nref: *h\n",
        ),
        ("base: &a [1]\nref: *a", ("ref",), False, "flow", "base: &a [1]\nref: false"),
        ("one: 'yes'\ntwo: 2", ("one",), "NO", "flow", "one: 'NO'\ntwo: 2"),
        ("x: {a: 0}", ("x",), [], "block", "x: []"),
    ],
)
def test_replace_at_the_original_position(raw, path, value, style, expected):
    tree = yaml.parse(raw)
    tree.replace(path, value, style=style)
    assert tree.render() == expected
    assert tree.get(path) == value
    assert yaml.load(tree) == yaml.load(expected)


def test_anchor_identity_and_document_numbers():
    tree = yaml.parse("first: x\n---\nmain: &m 1  # keep\ncopy: *m\n")
    tree.replace(("main",), {"n": 1}, document=-1, style="block")
    tree.rename(("main",), "on", document=1)
    expected = 'first: x\n---\n"on": &m  # keep\n  "n": 1\ncopy: *m\n'
    assert tree.render() == expected
    _, data = yaml.load_all(tree)
    assert data["on"] is data["copy"]
    tree.replace(("on",), 2.0, document=-1)
    assert type(tree.get(("copy",), document=1)) is float


@pytest.mark.parametrize(
    "raw,path,new,expected",
    [
        (": x\nb: 2", (None,), "key", "key: x\nb: 2"),
        ("x: {'old': 1, k: 2}", ("x", "old"), "it‘s", "x: {'it‘s': 1, k: 2}"),
        ("? |-\n  old\n: ok", ("old",), "new", '? "new"\n: ok'),
        ("k: x # a\nb: 1", ("k",), 0, "0: x # a\nb: 1"),
        (
            "a: 0\nname: # here\n  x: 3 # deep\nz: 9",
            ("name",),
            "yes",
            'a: 0\n"yes": # here\n  x: 3 # deep\nz: 9',
        ),
    ],
)
def test_rename_keys_without_rewriting_values(raw, path, new, expected):
    tree = yaml.parse(raw)
    tree.rename(path, new)
    assert tree.render() == expected
    assert yaml.load(tree) == yaml.load(expected)


@pytest.mark.parametrize(
    "source,op,path,value,error",
    [
        ("a: !!str 1", "replace", ("a",), 2, yaml.YAMLError),
        ("x: &a 1\nb: [&a 1]\ny: *a", "replace", ("b",), 0, yaml.YAMLError),
        ("a: !!map {}", "replace", ("a",), [2], yaml.YAMLError),
        ("a: &x [0]\nb: *x", "replace", ("b", 0), 7, KeyError),
        ("a: 1\nb: 2", "rename", ("a",), "b", yaml.DuplicateKeyError),
        ("a: 1\ntrue: 2", "rename", ("a",), 1, yaml.DuplicateKeyError),
        ("!!str foo: 2", "rename", ("foo",), 1, yaml.YAMLError),
        ("- a", "rename", (0,), "new", yaml.YAMLError),
        ("a: 1", "rename", (), 1, yaml.YAMLError),
        ("a: 1", "rename", ("missing",), "b", KeyError),
        ("&k name: x\ncopy: *k", "rename", ("name",), "new", yaml.YAMLError),
        ("a: 1", "rename", ("a",), [], TypeError),
    ],
)
def test_atomic_failures(source, op, path, value, error):
    stream = yaml.parse(source)
    original = stream.documents
    with pytest.raises(error):
        getattr(stream, op)(path, value)
    assert stream.render() == source and stream.documents is original


def test_flow_parent_keeps_flow_and_rejects_bad_styles():
    tree = yaml.parse("{k: 1}")
    tree.add(("test",), [1, 2], style="block")
    assert tree.render() == "{k: 1, test: [1, 2]}"
    with pytest.raises(ValueError, match="style"):
        tree.add(("test2",), 0, style="wrong")
    with pytest.raises(ValueError, match="style"):
        tree.replace(("test",), 1, style="wrong")


def test_replacing_block_text_does_not_leak_old_indentation():
    src = "a: |+ # keep\n  line\n    \n# following\nb: 1"
    tree = yaml.parse(src)
    tree.replace(("a",), "new")
    assert tree.render() == 'a: "new" # keep\n\n# following\nb: 1'


def test_preserve_a_sequence_item_anchor_ending_in_a_dash():
    tree = yaml.parse("- &slot- v # keep\n- *slot-\n")
    tree.replace((0,), {"x": 1}, style="block")
    assert tree.render() == "- &slot- # keep\n  x: 1\n- *slot-\n"
    first, second = yaml.load(tree)
    assert first is second


@pytest.mark.parametrize(
    "source,path,expected",
    [
        ("-", (0,), "- x: 1\n  z: 2"),
        ("- # empty\n- two", (0,), "- x: 1\n  z: 2 # empty\n- two"),
        ("-\tbar\n- two", (0,), "- x: 1\n  z: 2\n- two"),
        ("? a\n: -\tb\n  - c", ("a", 0), "? a\n: - x: 1\n    z: 2\n  - c"),
        ("\ufeff\t[]\n", (), "\ufeff x: 1\n z: 2\n"),
        ("foo:\r\n \tbar\r\n", ("foo",), "foo:\r\n  x: 1\r\n  z: 2\r\n"),
    ],
)
def test_block_replacement_requires_spaces_for_indentation(source, path, expected):
    tree = yaml.parse(source.encode("utf-8"))
    tree.replace(path, {"x": 1, "z": 2}, style="block")
    assert tree.render() == expected.encode("utf-8")
    assert tree.get(path) == {"x": 1, "z": 2}


@pytest.mark.parametrize("header", ["?", "? &key", "? &key # keep"])
def test_rename_empty_explicit_key(header):
    tree = yaml.parse(header + "\n: [value]\n")
    tree.rename((None,), "new")
    prefix, separator, comment = header.partition(" #")
    assert tree.render() == prefix + " new" + separator + comment + "\n: [value]\n"
    assert tree.get(("new",)) == ["value"]
