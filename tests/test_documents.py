import pytest

import justyaml as yaml


@pytest.mark.parametrize("codec", ["utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"])
@pytest.mark.parametrize("nl", ["\n", "\r\n", "\r"])
@pytest.mark.parametrize("prefix", ["\ufeff", "\ufeff# header", "\ufeff# header\n"])
def test_document_lifetime(codec, nl, prefix):
    raw = prefix.replace("\n", nl).encode(codec)
    tree = yaml.parse(raw)
    tree.append_document({"title": "雪"})
    first = tree.render()
    tree.append_document([1, 2], style="flow")
    assert yaml.load_all(tree) == [{"title": "雪"}, [1, 2]]
    assert tree.render() == first + (
        "---"
        + (nl if prefix.endswith("\n") else "\n")
        + "[1, 2]"
        + (nl if prefix.endswith("\n") else "\n")
    ).encode(codec)
    tree.remove_document()
    assert tree.render() == first
    tree.remove_document()
    assert tree.render() == raw + ("\n".encode(codec) if prefix == "\ufeff# header" else b"")
    assert not yaml.load_all(tree)


@pytest.mark.parametrize(
    "raw,idx,expected",
    [
        (
            "\ufeff# head\r\n--- 1 # first\n# keep\r\n--- 2\r\n",
            0,
            "\ufeff# head\r\n# keep\r\n--- 2\r\n",
        ),
        ("# head\n%YAML 1.2\n---\n# content\nx: a\n...\n# keep\n--- b", 0, "# head\n# keep\n--- b"),
        ("a\n---\n--- 3\n", -2, "a\n--- 3\n"),
        ("--- # empty\n...\n--- b", 0, "--- b"),
        ("--- |\n  line\n# neighbor\n--- b\n", 0, "# neighbor\n--- b\n"),
        ("a\n--- b\n...\nc\n", 1, "a\n...\nc\n"),
        ("a\n...\n--- b\n...\nc\n", 1, "a\n...\nc\n"),
        ("a\n--- b\n...\n%YAML 1.2\n--- c\n", 1, "a\n...\n%YAML 1.2\n--- c\n"),
        ("a\n--- b\n...\n--- c\n", 1, "a\n--- c\n"),
        ("--- &tag\n  x: 1\n# stay\n...\n--- b\n", 0, "# stay\n--- b\n"),
        ("x: foo\n---\n- a\n- b", 1, "x: foo\n"),
        ("---", 0, ""),
        (" \n  abc", 0, " \n"),
        ("foo: |+\n  x\n--- b\n\n--- c", 1, "foo: |+\n  x\n...\n\n--- c"),
        ("|\r\nabc\r\n--- b\n# stay\n--- c", 1, "|\r\nabc\r\n...\r\n# stay\n--- c"),
        ("a: >+\n  x\n--- b\n\n... # end\nc", 1, "a: >+\n  x\n... # end\n\nc"),
        ("|+\n  x\n--- b\n...\n\n# keep\n", 1, "|+\n  x\n...\n\n# keep\n"),
        ("\ufeffa\n...\n\ufeff--- b\n...\n\ufeff--- c", 1, "\ufeffa\n...\n\ufeff--- c"),
        ("\ufeffa\n...\n\ufeff--- b\n", 0, "\ufeff--- b\n"),
    ],
)
def test_document_removal(raw, idx, expected):
    tree = yaml.parse(raw)
    tree.remove_document(idx)
    assert tree.render() == expected
    assert yaml.load_all(tree) == yaml.load_all(expected)


@pytest.mark.parametrize("codec", ["utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"])
def test_bomless_document_removal_retains_detectable_encoding(codec):
    tree = yaml.parse("head\r\n...\r\n雪: 1\r\n".encode(codec))
    tree.remove_document(0)
    assert tree.render() == "---\r\n雪: 1\r\n".encode(codec)
    assert yaml.load_all(tree.render()) == yaml.load_all(tree) == [{"雪": 1}]


def test_document_failures_and_transactions(monkeypatch):
    tree = yaml.parse("foo: |\r\n  last")
    with pytest.raises(yaml.YAMLError, match="change other values"):
        tree.append_document(1)
    assert tree.render() == "foo: |\r\n  last"
    with pytest.raises(yaml.YAMLError, match="empty stream"):
        yaml.parse("").remove_document()
    with pytest.raises(IndexError):
        tree.remove_document(1)
    with pytest.raises(TypeError):
        tree.append_document((1,))
    tree = yaml.parse("a: 1")
    with tree.transaction() as draft:
        draft.append_document({"x": {"k": "yes"}}, indent=4)
        assert tree.render() == "a: 1"
    assert tree.render() == 'a: 1\n---\nx:\n    k: "yes"\n'
    old = tree.documents
    monkeypatch.setattr(yaml.emitter, "MAX_SIZE", len(tree.render()))
    with pytest.raises(yaml.LimitError):
        tree.append_document(None)
    assert tree.documents is old
    with pytest.raises(yaml.YAMLError, match="Unknown alias"):
        yaml.parse("*missing").append_document(1)
