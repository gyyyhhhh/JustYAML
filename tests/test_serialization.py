import math

import pytest

from justyaml import LimitError, dump, emitter, load


def test_block_document_is_readable_and_preserves_string_types():
    value = {
        "jobs": [
            {"name": "build", "steps": ["install", "on"], "env": {}},
            {"name": "check", "steps": [], "cmd": "test\nmore\n"},
        ],
        "yes": ["123", "3.0", "false", "NO", "null", ""],
    }
    text = dump(value, style="block")
    assert text == (
        "jobs:\n"
        "  - name: build\n"
        "    steps:\n"
        "      - install\n"
        '      - "on"\n'
        "    env: {}\n"
        "  - name: check\n"
        "    steps: []\n"
        '    cmd: "test\\nmore\\n"\n'
        '"yes":\n'
        '  - "123"\n'
        '  - "3.0"\n'
        '  - "false"\n'
        '  - "NO"\n'
        '  - "null"\n'
        '  - ""\n'
    )
    assert load(text) == value


@pytest.mark.parametrize("style", ["block", "flow"])
def test_key_order_and_nested_sorting(style):
    value = {"z": 2, "a": {"on": None, "b": 3}}
    assert list(load(dump(value, style=style))) == ["z", "a"]
    ordered = load(dump(value, style=style, sort_keys=True))
    assert list(ordered) == ["a", "z"]
    assert list(ordered["a"]) == ["b", "on"]
    assert load(dump({2: 3, "x": 4}, style=style, sort_keys=True)) == {2: 3, "x": 4}


@pytest.mark.parametrize("style", ["block", "flow"])
def test_compound_and_very_long_keys(style):
    value = {
        ("a", 1, ("x",)): [[], {}],
        frozenset({("z", (1, 2)), ("a", 2)}): {"one": math.inf},
        "k" * 1025: 1,
    }
    emitted = dump(value, style=style)
    assert load(emitted) == value
    assert dump(load(emitted), style=style) == emitted


def test_indent_and_parameter_validation():
    assert dump({"a": {"b": [1, [2]]}}, style="block", indent=4) == (
        "a:\n    b:\n        - 1\n        - - 2\n"
    )
    for wrong in [True, 2.5, 0, -2]:
        with pytest.raises(ValueError, match="indent"):
            dump([], style="block", indent=wrong)
    with pytest.raises(ValueError, match="style"):
        dump(1, style="yaml")
    with pytest.raises(LimitError, match="size"):
        dump({"a": [0]}, style="block", indent=10**30)


@pytest.mark.parametrize("style", ["flow", "block"])
def test_recursive_values_and_container_budget(style):
    cyclic = {}
    cyclic["self"] = cyclic
    with pytest.raises(LimitError):
        dump(cyclic, style=style)
    with pytest.raises(LimitError):
        dump([0] * 100000, style=style)
    with pytest.raises(LimitError):
        dump(dict.fromkeys(range(50000)), style=style)


@pytest.mark.parametrize("value", [{"one": ["雪", {"ok": None}]}, {("a",): {}, 1: {"b": 1}}, []])
def test_exact_utf8_output_budget_in_block_style(monkeypatch, value):
    text = dump(value, style="block")
    size = len(text.encode())
    monkeypatch.setattr(emitter, "MAX_SIZE", size)
    assert dump(value, style="block") == text
    monkeypatch.setattr(emitter, "MAX_SIZE", size - 1)
    with pytest.raises(LimitError, match="size"):
        dump(value, style="block")


def test_nested_frozen_mapping_uses_block_indentation():
    mapping = frozenset({("x", 1), ("z", 2)})
    text = dump({"parent": mapping}, style="block")
    assert text == "parent:\n  x: 1\n  z: 2\n"
    assert load(text) == {"parent": dict(mapping)}
