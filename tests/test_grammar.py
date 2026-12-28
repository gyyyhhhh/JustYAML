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


@pytest.mark.parametrize(
    "source, expected",
    [
        ("'  a\tb  ''c'' \\d  '", "  a\tb  'c' \\d  "),
        ("'a  \r\n  b\t\n\n  c  '", "a b\nc  "),
        ('"a\\t \t\n  b \\ \n  c"', "a\t b   c"),
        ('"  a \\\r\n   b\\\n\n  c  "', "  a b\nc  "),
        ('"\\x20\\u03bb\\U0001f642\\n\\"end"', ' λ🙂\n"end'),
        ("'" + "🌸 界  " * 8000 + "'", "🌸 界  " * 8000),
    ],
    ids=["apostrophes", "fold", "escaped-space", "continuations", "escapes", "long"],
)
def test_quoted_runs_keep_only_significant_whitespace(source, expected):
    assert load(source) == expected


def test_unclosed_quote_reports_end_position():
    with pytest.raises(YAMLError, match="Unclosed quoted scalar") as error:
        load('field: "a\\n b\r\n  tail')
    assert (error.value.line, error.value.column) == (2, 7)


def test_sequence_distinguishes_items_pairs_and_omitted_values():
    assert load("[word, ? key, a: 1, {flag}, [x], : missing]") == [
        "word",
        {"key": None},
        {"a": 1},
        {"flag": None},
        ["x"],
        {None: "missing"},
    ]
