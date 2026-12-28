import math

import pytest

from justyaml import DuplicateKeyError, LimitError, YAMLError, audit, events, load, load_all


def test_types():
    assert load("!!float 7") == 7.0
    assert type(load("!!float 7")) is float
    assert load("[true, False, yes, 1e3, .5, 0o11]") == [True, False, "yes", 1000, 0.5, 9]
    assert type(load("4.00")) is int
    assert type(load("4.00", preserve_floats=True)) is float
    assert type(load("!!float 4.00")) is float
    assert math.copysign(1, load("-0.00")) == -1
    assert load("!local 42") == "42"
    assert load("!!str false") == "false"
    assert load("!!bool 'True'") is True
    assert load("!!null ~") is None
    assert load("2020-01-01") == "2020-01-01"
    assert load("# empty") is None


def test_structured_keys():
    assert load("[a, b]: 3") == {("a", "b"): 3}
    assert load("{a: 1}: ok") == {frozenset({("a", 1)}): "ok"}
    with pytest.raises(DuplicateKeyError):
        load("[1, 2]: 1\n[1, 2]: 2")


def test_nonconstructing_stream_and_alias_scope():
    assert load_all("---\n1\n...\n\ufeff---\na: v") == [1, {"a": "v"}]
    assert "=ALI *v" in events("*v")
    with pytest.raises(YAMLError, match="Unknown"):
        load_all("--- &v a\n--- *v")
    with pytest.raises(YAMLError, match="Multiple"):
        load("a\n--- b")
    with pytest.raises(LimitError):
        load("9" * 641)
    with pytest.raises(LimitError):
        load(" " * (16 * 1024 * 1024 + 1))


@pytest.mark.parametrize(
    "data", ["!!int abc", "!!bool 'no'", "!!float NaN", "!!int []", "!!map true"]
)
def test_incompatible_tag(data):
    with pytest.raises(YAMLError):
        load(data)


def test_boolean_audit_coordinates():
    warnings = audit("a: yes\nb: ['no', OFF, !!str on]")
    assert [(w.value, w.line, w.column, w.legacy_boolean) for w in warnings] == [
        ("yes", 1, 4, True),
        ("OFF", 2, 11, False),
    ]
    assert audit("\ufeffx: yes")[0].column == 4


def test_reused_nested_anchor():
    value = load("outer: &config\n  inner: &config latest\ncopy: *config")
    assert value == {"outer": {"inner": "latest"}, "copy": "latest"}


def test_aliases_cannot_bypass_collection_nesting_limit():
    # Every definition is shallow in the input. As a mapping key the last
    # alias would require recursively freezing the entire expanded sequence.
    layers = []
    for index in range(11):
        item = "leaf" if index == 0 else f"*a{index - 1}"
        layers.append(f"x{index}: &a{index} " + "[" * 65 + item + "]" * 65)
    with pytest.raises(LimitError, match="nesting"):
        load("\n".join(layers) + "\n? *a10\n: value")


@pytest.mark.parametrize("outer, end", [("[", "]"), ("{key: ", "}")])
def test_expanded_height_at_limit(outer, end):
    source = "base: &b " + "[" * 98 + "ok" + "]" * 98 + "\ncopy: "
    assert "copy" in load(source + outer + "*b" + end)
    with pytest.raises(LimitError, match="nesting"):
        load(source + outer * 2 + "*b" + end * 2)
