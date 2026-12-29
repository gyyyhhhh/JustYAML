import json
import math
from pathlib import Path
from runpy import run_path

import pytest

import justyaml


def test_nan_keys_and_type_sensitive_edit_validation():
    tree = justyaml.parse(".nan: 1\n")
    tree.set((float("nan"),), 2)
    assert justyaml.load(tree)[next(iter(justyaml.load(tree)))] == 2
    assert not justyaml.emitter._same({"a": 1}, {})
    assert not justyaml.emitter._same({1: "x"}, {True: "x"})
    assert justyaml.emitter._same({float("nan"): 1}, {math.nan: 1})


def test_adaptive_and_explicit_indent():
    tree = justyaml.parse("server:\n    host: localhost\n    port: 80\n")
    tree.add(("server", "tls"), {"cert": "a.pem"}, style="block")
    assert "    tls:\n        cert: a.pem" in tree.render()
    tree.replace(("server", "tls"), {"cert": "b.pem"}, style="block", indent=2)
    assert "    tls:\n      cert: b.pem" in tree.render()


def test_get_preserve_floats_and_empty_stream_error():
    tree = justyaml.parse("value: 4.0\n")
    assert type(tree.get(("value",))) is int
    assert type(tree.get(("value",), preserve_floats=True)) is float
    with pytest.raises(justyaml.YAMLError, match="empty stream"):
        justyaml.parse("# comment only\n").add(("value",), 1)


def test_playground_preserves_date_and_bytes_types():
    browser = run_path(str(Path(__file__).resolve().parents[1] / "web/compare.py"))
    result = json.loads(browser["compare"]("date: 2026-01-01\nblob: !!binary YQ==\n"))
    rows = {row[0]: row for row in result["rows"]}
    assert rows["date"][2][1] == "date"
    assert rows["blob"][2][1] == "bytes"


def test_edit_nan_paths_and_nested_keys():
    tree = justyaml.parse("a: 1\n")
    tree.replace((), {float("nan"): {"x": 1}})
    tree.add((float("nan"), "k"), 2)
    tree.remove((float("nan"), "x"))
    tree.rename((float("nan"),), "renamed")
    tree.add((float("nan"),), 3)
    with pytest.raises(justyaml.DuplicateKeyError):
        tree.add((float("nan"),), 4)
    tree.remove((float("nan"),))
    assert justyaml.load(tree) == {"renamed": {"k": 2}}
    assert not justyaml.emitter._same({1.0: 1}, {1: 1})
    assert not justyaml.emitter._same({(True,): 1}, {(1,): 1})
    assert justyaml.emitter._same(
        {frozenset({("a", float("nan"))}): 1}, {frozenset({("a", math.nan)}): 1}
    )
    assert not justyaml.parse("1: ok").exists((True,))
    with pytest.raises(KeyError):
        justyaml.parse("true: ok").remove((1,))


def test_edit_values_have_one_contract():
    tree = justyaml.parse("a: 1\n")
    for obj in [(1, 2), frozenset({("key", 1)}), [("nested",)]]:
        for operation, key in [(tree.add, "new"), (tree.replace, "a")]:
            with pytest.raises(TypeError, match="lists and mappings"):
                operation((key,), obj)
            with pytest.raises(ValueError, match="indent"):
                operation((key,), 1, indent=False)
    with pytest.raises(justyaml.LimitError):
        tree.replace(("a",), [1], style="block", indent=10**28)
    assert tree.render() == "a: 1\n"


def test_indent_from_siblings_and_get_alias_floats():
    tree = justyaml.parse("a:\n    port: 1\nb: null\n")
    tree.replace(("b",), {"v": 1}, style="block")
    tree.add(("c",), {"v": 2}, style="block")
    assert tree.render().endswith("b:\n    v: 1\nc:\n    v: 2\n")
    tree.add(("c", "x"), [0], style="block", indent=3)
    assert tree.render().endswith("    x:\n       - 0\n")
    tree = justyaml.parse("a: &a [4.0]\nb: *a")
    assert type(tree.get(("b",), preserve_floats=True)[0]) is float


@pytest.mark.parametrize("raw", ["", "# header\n"])
def test_empty_has_no_edit_targets(raw):
    tree = justyaml.parse(raw)
    for edit in (
        lambda: tree.replace((), 0),
        lambda: tree.set((), 1),
        lambda: tree.rename(("a",), "b"),
        lambda: tree.remove(("a",)),
    ):
        with pytest.raises(justyaml.YAMLError, match="empty stream"):
            edit()
    assert not tree.exists(()) and tree.get((), 42) == 42 and tree.render() == raw


def test_timestamp_types_are_differences():
    browser = run_path(str(Path(__file__).resolve().parents[1] / "web/compare.py"))
    data = json.loads(browser["compare"]("time: 2026-01-01T10:30:00Z\ndate: 2026-01-01\n"))
    assert [row[2][1] for row in data["rows"]] == ["datetime", "date"]
    assert data["justyamlMarks"] == data["pyyamlMarks"] == [0, 1]


def test_playground_typed_keys_do_not_hide_value_differences():
    browser = run_path(str(Path(__file__).resolve().parents[1] / "web/compare.py"))
    data = json.loads(browser["compare"]("items:\n  - 2026-01-01: on\n  - !!binary YQ==: value"))
    assert [row[0] for row in data["rows"]] == [
        'items[0]["2026-01-01"] (key)',
        'items[0]["2026-01-01"]',
        'items[1]["YQ=="] (key)',
    ]
    assert [row[2][1] for row in data["rows"]] == ["date", "boolean", "bytes"]
    assert data["justyamlKeyMarks"] == data["pyyamlKeyMarks"] == [1, 2]
    assert data["justyamlMarks"] == data["pyyamlMarks"] == [0]


def test_compatibility_audit_finds_yaml11_hazards():
    findings = justyaml.audit_compat("yes: 0644\nratio: 1:30\ndate: 2026-01-01\n<<: *defaults\n")
    assert [(item.kind, item.value) for item in findings] == [
        ("legacy_boolean", "yes"),
        ("legacy_octal", "0644"),
        ("sexagesimal", "1:30"),
        ("implicit_timestamp", "2026-01-01"),
        ("merge_key", "<<"),
    ]
    assert justyaml.audit_compat("yes", checks={"legacy_boolean"})[0].kind == "legacy_boolean"


@pytest.mark.parametrize("value", ["a\nb", "a\nb\n", "a\nb\n\n", "  a\n  b"])
def test_multiline_block_dump_roundtrips(value):
    rendered = justyaml.dump({"text": value}, style="block", multiline="block")
    assert justyaml.load(rendered) == {"text": value}


def test_document_append_and_remove_preserve_stream_shape():
    tree = justyaml.parse("first: 1\r\n")
    tree.append_document({"second": "two"})
    assert tree.render() == "first: 1\r\n---\r\nsecond: two\r\n"
    tree.remove_document(0)
    assert justyaml.load_all(tree) == [{"second": "two"}]
    tree.remove_document()
    assert justyaml.load_all(tree) == []
