"""Run every active case of yaml-test-suite data-2022-01-17."""
import json

import pytest

import justyaml as yaml
from fixtures import verified

DATA = verified("suite")
IDS = sorted(key[:-8] for key in DATA if key.endswith("/in.yaml"))
assert len(IDS) == 402
assert len({key.split("/")[0] for key in IDS}) == 350
assert sum(f"{i}/error" in DATA for i in IDS) == 94
assert sum(f"{i}/in.json" in DATA and f"{i}/error" not in DATA for i in IDS) == 279


def json_stream(data):
    decoder = json.JSONDecoder()
    text = data.decode().lstrip()
    while text:
        obj, end = decoder.raw_decode(text)
        yield obj
        text = text[end:].lstrip()


@pytest.mark.parametrize("case", IDS)
def test_suite(case):
    prefix = case + "/"
    data = DATA[prefix + "in.yaml"]
    if prefix + "error" in DATA:
        # The oracle specifies a rejection, not the exact point of failure.
        # Three negative tests also ship legacy JSON files.
        with pytest.raises(yaml.YAMLError):
            list(yaml.events(data))
        with pytest.raises(yaml.YAMLError):
            yaml.load_all(data)
        return
    expected = DATA[prefix + "test.event"].decode()
    assert "".join(event + "\n" for event in yaml.events(data)) == expected
    assert yaml.parse(data).render() == data
    if prefix + "in.json" in DATA:
        expected = list(json_stream(DATA[prefix + "in.json"]))
        actual = yaml.load_all(data)
        # Preserve type distinctions between numbers, booleans and strings.
        assert json.dumps(actual, sort_keys=True, allow_nan=False) == json.dumps(
            expected, sort_keys=True, allow_nan=False
        )
