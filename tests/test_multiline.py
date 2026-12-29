import random

import pytest

import justyaml as yaml


@pytest.mark.parametrize(
    "value,expected",
    [
        ("a\nb", "|-\n  a\n  b\n"),
        ("a\n", "|\n  a\n"),
        ("a\n\n", "|+\n  a\n\n"),
        ("  a\nb", "|2-\n    a\n  b\n"),
        ("\n", "|+\n\n"),
        ("\n\n", "|2+\n\n\n"),
        ("abc\r\ndef", '"abc\\r\\ndef"\n'),
        ("a\n\x00", '"a\\n\\u0000"\n'),
    ],
)
def test_multiline_output(value, expected):
    assert yaml.dump(value, style="block", multiline="block") == expected
    assert yaml.load(expected) == value
    assert yaml.dump(value, multiline="block") == yaml.dump(value)
    assert yaml.dump(value, style="block") == yaml.dump(value, style="block", multiline="quoted")


def test_multiline_budget(monkeypatch):
    value = {"key": "雪\n  two\n\n\n", "nested": ["\n text", "ok"]}
    out = yaml.dump(value, style="block", multiline="block", indent=4)
    assert yaml.load(out) == value
    for delta in [0, 1]:
        monkeypatch.setattr(yaml.emitter, "MAX_SIZE", len(out.encode()) - delta)
        if delta:
            with pytest.raises(yaml.LimitError):
                yaml.dump(value, style="block", multiline="block", indent=4)
        else:
            assert yaml.dump(value, style="block", multiline="block", indent=4) == out
    with pytest.raises(ValueError, match="multiline"):
        yaml.dump("", multiline="literal")
    with pytest.raises(yaml.LimitError):
        yaml.dump("a\nb", style="block", multiline="block", indent=10**20)


def test_multiline_nested_property():
    rng = random.Random(790)
    for _ in range(750):
        text = "".join(rng.choices(" abc雪\n\n\n   :#-|\ufeff", k=rng.randrange(1, 65)))
        for value in (text, {"x\ny": [text, {"deep": text}], "tail": False}):
            data = yaml.dump(
                value, style="block", multiline="block", indent=rng.choice([1, 2, 4, 9, 10])
            )
            assert yaml.load(data) == value, data


def test_reject_oversized_input_before_literal_expansion(monkeypatch):
    monkeypatch.setattr(yaml.emitter, "MAX_SIZE", 16)
    with pytest.raises(yaml.LimitError):
        yaml.dump("x\n" * 10, style="block", multiline="block")
