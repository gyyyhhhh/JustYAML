import pytest

import justyaml as yaml


def test_resolution():
    assert yaml.load("a: [NO, yes, on, true, False, null, 0o17, 0x2A, 012]") == {
        "a": ["NO", "yes", "on", True, False, None, 15, 42, 12]
    }
    assert len(yaml.audit("a: [NO, yes, on, 'off']")) == 3
    for text in ["a: x\na: y", "a: {b: 1, b: 2}", "0xA: 1\n10: 2"]:
        with pytest.raises(yaml.DuplicateKeyError):
            yaml.load(text)
    assert yaml.load("x: 1\nx: 2", strict_duplicate_keys=False) == {"x": 2}
    assert yaml.load("!!python/object:demo.Example {data: sample}") == {"data": "sample"}


def test_editor():
    original = b"\xef\xbb\xbf# release\r\nservers:\r\n  - host: 'one' # keep\r\n    port: 80\r\n"
    tree = yaml.parse(original)
    assert tree.render() == original
    tree.set(("servers", 0, "host"), "O'Brien")
    tree.set(("servers", 0, "port"), 443)
    expected = original.replace(b"one", b"O''Brien").replace(b"80", b"443")
    assert tree.render() == expected
    assert yaml.load(expected)["servers"][0]["port"] == 443
    payload = {"a": ["NO", True, 3, 0.1, "a:\n", None, "false", {}, []]}
    assert yaml.load(yaml.dump(payload)) == payload


def test_bounds():
    with pytest.raises(yaml.LimitError):
        yaml.load("x: &a [*a]")
    with pytest.raises(yaml.LimitError):
        yaml.load("[" * 1000 + "]" * 1000)
    with pytest.raises(yaml.LimitError):
        yaml.load("a: &a [x, y]\nb: [*a, *a, *a]", max_nodes=8)
    with pytest.raises(yaml.LimitError):
        yaml.load("a: &a [1]\nb: &b [*a]\nc: [*b]", max_alias_depth=1)
