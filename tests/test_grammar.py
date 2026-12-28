import pytest

from justyaml import YAMLError, events, load


@pytest.mark.parametrize(
    "source",
    [
        b"\x80",
        "a\x00b",
        "a:\x7f",
        "&",
        "!",
    ],
)
def test_lexical_boundaries(source):
    if source == "!":
        assert load(source) == ""
    else:
        with pytest.raises(YAMLError):
            list(events(source))


@pytest.mark.parametrize(
    "source",
    [
        "!x%2 bad",
        "!x%ff bad",
        "!<bad tag> text",
        "!<> x",
        "&one &two value",
        "!a !b value",
        "&a\n&b\nvalue",
        r'"\u0zz0"',
        r'"\U00110000"',
        r'"\udfff"',
        "'unfinished",
        "%TAG !x! a\n%TAG !x! b\n--- !x!k 1",
        "%\n--- 1",
        "[!<abc>invalid]",
        "{a: ? value}",
        "  a: 1\n \tb: 2",
    ],
)
def test_invalid_syntax(source):
    with pytest.raises(YAMLError):
        list(events(source))


def test_blank_block_before_next_key():
    assert load("a: |+\n  \nb: value") == {"a": "\n", "b": "value"}
    with pytest.raises(YAMLError, match="Over-indented"):
        load("a: |\n    \n  content")
