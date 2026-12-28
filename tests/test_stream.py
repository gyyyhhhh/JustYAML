"""Reading a parsed stream must reuse syntax but never share resolved state."""

import pytest

import justyaml as yaml
from justyaml.parser import Parser


def test_read_current_snapshot_without_reparsing(monkeypatch):
    raw = b"\xef\xbb\xbfon: [yes, 4.00]\r\n---\r\nnext: NO"
    tree = yaml.parse(raw)
    first = yaml.events(tree)
    assert next(first) == "+STR"
    tree.set(("on", 0), False)
    assert ["+STR", *first] == list(yaml.events(raw))
    edited = raw.replace(b"yes", b"false")
    expected = list(yaml.events(edited)), yaml.audit(edited), yaml.load_all(edited)

    def reject_parse(*args):
        pytest.fail("The existing document tree was parsed again")

    monkeypatch.setattr(Parser, "__init__", reject_parse)
    assert (list(yaml.events(tree)), yaml.audit(tree), yaml.load_all(tree)) == expected
    assert tree.render() == edited
    with pytest.raises(yaml.YAMLError, match="Multiple documents"):
        yaml.load(tree)


def test_resolution_options_and_alias_identity_are_local_to_one_read():
    tree = yaml.parse("x: &a [4.00]\ny: *a")
    first = yaml.load(tree)
    assert first["x"] is first["y"]
    assert type(first["x"][0]) is int
    first["x"].clear()
    second = yaml.load(tree, preserve_floats=True)
    assert second["x"] is second["y"]
    assert type(second["x"][0]) is float
    with pytest.raises(yaml.LimitError, match="alias depth"):
        yaml.load(tree, max_alias_depth=0)
    assert yaml.load(tree)["x"] == [4]


def test_resolution_budget_and_scope_across_cached_documents():
    tree = yaml.parse("--- &a one\n--- &a two")
    assert yaml.load_all(tree, max_nodes=2) == ["one", "two"]
    with pytest.raises(yaml.LimitError, match="node limit"):
        yaml.load_all(tree, max_nodes=1)
    with pytest.raises(yaml.YAMLError, match="Unknown alias"):
        yaml.load_all(yaml.parse("--- &a one\n--- *a"))


def test_syntax_views_do_not_require_resolution():
    tree = yaml.parse("k: on\nk: 2")
    assert "=VAL :on" in yaml.events(tree)
    assert yaml.audit(tree)[0].value == "on"
    assert yaml.load(tree, strict_duplicate_keys=False) == {"k": 2}
    with pytest.raises(yaml.DuplicateKeyError) as error:
        yaml.load(tree)
    assert (error.value.line, error.value.column) == (2, 1)


def test_validation_is_opt_in_and_preserves_raw_source():
    source = b"--- &a on\r\n--- &a off\r\n"
    checked = yaml.parse(source, validate=True)
    assert checked.render() == source
    assert yaml.load_all(checked) == ["on", "off"]
    bad = b"--- &a on\r\n--- *a"
    assert yaml.parse(bad).render() == bad
    with pytest.raises(yaml.YAMLError, match="Unknown alias"):
        yaml.parse(bad, validate=True)
    with pytest.raises(yaml.DuplicateKeyError):
        yaml.parse("key: 1\nkey: 2", validate=True)


def test_raw_event_stream_stays_lazy_between_documents():
    lines = yaml.events("first\n---\nbroken: [")
    assert [next(lines) for _ in range(4)] == ["+STR", "+DOC", "=VAL :first", "-DOC"]
    with pytest.raises(yaml.YAMLError):
        next(lines)


def test_iter_load_is_lazy_and_load_still_validates_the_entire_input():
    data = b"--- null\n--- [a, b]\n---\nbroken: ["
    docs = yaml.iter_load(data)
    assert iter(docs) is docs
    assert next(docs) is None
    assert next(docs) == ["a", "b"]
    with pytest.raises(yaml.YAMLError, match="flow collection"):
        next(docs)
    with pytest.raises(yaml.YAMLError, match="flow collection"):
        yaml.load(data)
    assert list(yaml.iter_load("# empty")) == []


def test_iter_load_uses_a_stable_snapshot_and_retains_stream_limits():
    tree = yaml.parse("first: 4.00\n--- [yes]\n--- *bad")
    values = yaml.iter_load(tree, preserve_floats=True)
    assert type(next(values)["first"]) is float
    tree.set((0,), 2, document=1)
    assert next(values) == ["yes"]
    with pytest.raises(yaml.YAMLError, match="Unknown alias"):
        next(values)
    values = yaml.iter_load(tree, max_nodes=4)
    assert next(values) == {"first": 4}
    with pytest.raises(yaml.LimitError, match="node limit"):
        next(values)
    assert list(yaml.iter_load("{x: 1, x: 2}\n--- 3", strict_duplicate_keys=False)) == [{"x": 2}, 3]
