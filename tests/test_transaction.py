import pytest

import justyaml as yaml
from justyaml.parser import Parser


@pytest.mark.parametrize("codec", ["utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"])
def test_cross_document_commit_keeps_the_parent_isolated(codec):
    source = "\ufeffon: push  # trigger\r\nsteps: [old, build]\n---\r\nretries: 2\r"
    tree = yaml.parse(source.encode(codec), validate=True)
    before = tree.documents
    with tree.transaction() as draft:
        assert draft is not tree and draft.documents is before
        draft.remove(("steps", 0))
        draft.add(("steps", 1), {"run": "echo 雪"})
        draft.set(("steps", 1, "run"), "echo changed")
        draft.set(("retries",), 3, document=1)
        assert draft.quote_legacy_booleans() == 1
        assert tree.documents is before
        assert tree.render() == source.encode(codec)
        assert yaml.load_all(draft) == [
            {"on": "push", "steps": ["build", {"run": "echo changed"}]},
            {"retries": 3},
        ]
    expected = (
        '\ufeff"on": push  # trigger\r\nsteps: [build, {run: "echo changed"}]\n---\r\nretries: 3\r'
    )
    assert tree.render() == expected.encode(codec)
    draft.remove(("steps", 1))
    assert tree.render() == expected.encode(codec)


@pytest.mark.parametrize("exception", [KeyError, RuntimeError, yaml.DuplicateKeyError])
def test_transaction_aborts_on_library_or_caller_errors(exception):
    original = b"list: [one, two]\n---\nmode: auto"
    tree = yaml.parse(original)
    before = tree.documents
    with pytest.raises(exception), tree.transaction() as draft:
        draft.set(("mode",), 0, document=-1)
        draft.add(("list", 2), "third")
        if exception is KeyError:
            draft.remove(("missing",))
        elif exception is yaml.DuplicateKeyError:
            draft.add(("mode",), 1, document=-1)
        else:
            raise RuntimeError("application rejected the proposed configuration")
    assert tree.render() == original
    assert tree.documents is before


def test_nested_drafts_and_conflicts_do_not_overwrite_a_newer_parent():
    tree = yaml.parse("jobs: [build]")
    with tree.transaction() as draft:
        with draft.transaction() as nested:
            nested.add(("jobs", 1), "test")
        assert yaml.load(draft) == {"jobs": ["build", "test"]}
        assert yaml.load(tree) == {"jobs": ["build"]}
    with pytest.raises(yaml.YAMLError, match="changed"), tree.transaction() as stale:
        stale.remove(("jobs", 0))
        tree.add(("jobs", 2), "deploy")
    assert tree.render() == "jobs: [build, test, deploy]"


def test_no_duplicate_parse_for_open_or_commit(monkeypatch):
    tree = yaml.parse("a: 1\nb: 2\n--- *unknown")
    calls = []
    original = Parser.__init__

    def record(parser, data):
        calls.append(data)
        original(parser, data)

    monkeypatch.setattr(Parser, "__init__", record)
    with tree.transaction() as draft:
        draft.set_many([(("a",), 2), (("b",), 1)])
    assert calls == [tree.render()]
    assert tree.render() == "a: 2\nb: 1\n--- *unknown"


@pytest.mark.parametrize("at_end", [True, False])
def test_change_iterator_cannot_invalidate_pending_source_offsets(at_end):
    tree = yaml.parse("one: 1\ntwo: 2")

    def changes():
        yield ("one",), 10
        tree.add(("three",), 3)
        if not at_end:
            yield ("two",), 20

    with pytest.raises(yaml.YAMLError, match="changed"):
        tree.set_many(changes())
    assert tree.render() == "one: 1\ntwo: 2\nthree: 3"
