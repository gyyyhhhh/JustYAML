"""Exercise additions and removals on the pinned corpus, including nested collections."""

import argparse
import copy
import hashlib
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "oracle")]

from fixtures import REPOS, verified

import justyaml

KEY = "justyaml-test-field"
VALUE = {"region": "NO", "ports": [80, 443], "comment": "# 雪"}


def collections(node, value, path=()):
    """Derive paths from the resolved values, independently of editor path lookup."""
    if node.kind == "seq":
        # Exercise insertion at the head, including compact block sequences.
        yield path, 0, node
        for i, child in enumerate(node.children):
            yield from collections(child, value[i], path + (i,))
    if node.kind == "map":
        assert KEY not in value
        yield path, KEY, node
        for i, (key, item) in enumerate(value.items()):
            if node.children[2 * i].kind == "scalar":
                yield from collections(node.children[2 * i + 1], item, path + (key,))


def check_target(tree, expected, index, path, key, *, restored=None, style="flow"):
    trial = copy.copy(tree)
    reference = copy.deepcopy(expected)
    parent = reference[index]
    for step in path:
        parent = parent[step]
    if isinstance(parent, dict):
        parent[key] = VALUE
    else:
        parent.insert(key, VALUE)
    target = path + (key,)
    trial.add(target, VALUE, document=index, style=style)
    assert trial.exists(target, document=index) and trial.get(target, document=index) == VALUE
    assert justyaml.load_all(trial.render()) == reference
    trial.remove(target, document=index)
    if isinstance(parent, dict):
        assert not trial.exists(target, document=index)
    assert justyaml.load_all(trial) == expected
    original = tree.render() if restored is None else restored
    assert trial.render() == original, (trial.render(), original)


def check_suite():
    """Exercise all direct collection paths in loadable upstream examples."""
    streams = targets = promoted = 0
    for name, raw in verified("suite").items():
        if not name.endswith("/in.yaml"):
            continue
        try:
            tree = justyaml.parse(raw, validate=True)
        except justyaml.YAMLError:
            # The separate frozen gate checks every syntax outcome. Only
            # streams that resolve under default settings can be edited here.
            continue
        streams += 1
        expected = justyaml.load_all(tree)
        for index, doc in enumerate(tree.documents):
            for path, key, node in collections(doc.root, expected[index]):
                restored = raw
                if node.style == "{}" and node.entry_starts == (node.start,):
                    # A second key promotes a bare sequence pair to an explicit
                    # mapping. Retaining exactly the two braces is intentional.
                    assert tree.text.encode() == raw
                    a, b = node.start, node.end
                    restored = (tree.text[:a] + "{" + tree.text[a:b] + "}" + tree.text[b:]).encode()
                    promoted += 1
                check_target(tree, expected, index, path, key, restored=restored)
                check_target(tree, expected, index, path, key, restored=restored, style="block")
                targets += 1
    print(
        f"suite_loadable={streams} collection_edits={targets} block_edits={targets} promoted_pairs={promoted}",
        flush=True,
    )
    assert (streams, targets, promoted) == (306, 419, 14)


def check_append(tree, expected, index, path, node):
    """Return False only for a verified refusal to change the last block scalar."""
    leaf = node
    while leaf.children:
        leaf = leaf.children[-1]
    if (
        leaf.style in ("|", ">")
        and leaf.end == len(tree.text)
        and not tree.text.endswith("\n")
        and "-" not in tree.text[leaf.start :].split("\n", 1)[0].split("#")[0]
    ):
        trial = copy.copy(tree)
        try:
            trial.add(path + (len(node.children),), VALUE, document=index)
        except justyaml.YAMLError as error:
            assert "change other values" in str(error)
            assert trial.render() == tree.render()
            return False
        raise AssertionError("Missing protection for the final block scalar")
    check_target(tree, expected, index, path, len(node.children))
    check_target(tree, expected, index, path, len(node.children), style="block")
    return True


def entries(root, value):
    for path, _, node in collections(root, value):
        parent = value
        for part in path:
            parent = parent[part]
        if isinstance(parent, list):
            for i in range(len(parent)):
                yield path + (i,)
        else:
            for i, key in enumerate(parent):
                if node.children[2 * i].kind == "scalar":
                    yield path + (key,)


def check_deletions(tree, expected, index, data):
    """Remove existing entries, including whole subtrees, on independent copies."""
    paths = list(entries(tree.documents[index].root, expected[index]))
    if not paths:
        return 0, 0, 0
    removed = nested = protected = 0
    sample = int.from_bytes(hashlib.sha256(data).digest(), "big") % len(paths)
    for i in sorted({0, sample, len(paths) - 1}):
        path = paths[i]
        trial = copy.copy(tree)
        model = copy.deepcopy(expected)
        parent = model[index]
        for key in path[:-1]:
            parent = parent[key]
        old = parent.pop(path[-1])
        try:
            trial.remove(path, document=index)
        except justyaml.YAMLError as error:
            assert "Removing this anchor" in str(error)
            assert trial.render() == data
            protected += 1
        else:
            assert repr(justyaml.load_all(trial.render())) == repr(model), path
            removed += 1
            nested += isinstance(old, (list, dict))
    return removed, nested, protected


def check_model(tree, expected):
    """Run new operations in a draft and compare each transition to a private model."""
    if not expected:
        # Two Home Assistant files consist entirely of comments.
        assert not tree.exists(()) and tree.get((), "missing") == "missing"
        try:
            tree.add((KEY,), VALUE, style="block")
        except IndexError:
            return
        raise AssertionError("A comment-only input has no collection")
    model = copy.deepcopy(expected)
    original = tree.documents
    renamed = KEY + "-renamed"
    collision = False
    try:
        with tree.transaction() as draft:
            draft.add((KEY,), VALUE, style="block")
            model[0][KEY] = VALUE
            assert justyaml.load_all(draft.render()) == model
            draft.rename((KEY,), renamed)
            model[0][renamed] = model[0].pop(KEY)
            assert not draft.exists((KEY,)) and draft.get((renamed,)) == VALUE
            assert justyaml.load_all(draft.render()) == model
            for new in ["NO", [VALUE], {"mode": "off"}]:
                draft.replace((renamed,), new, style="block")
                model[0][renamed] = new
                assert draft.get((renamed,)) == new
                assert justyaml.load_all(draft.render()) == model
            collision = True
            draft.rename((renamed,), next(iter(expected[0])))
    except justyaml.DuplicateKeyError:
        assert collision and tree.documents is original
        return
    raise AssertionError("A duplicate rename must roll back the draft")


def check_file(task):
    name, data, exhaustive = task
    tree = justyaml.parse(data)
    expected = justyaml.load_all(data)
    check_model(tree, expected)
    count = refused = 0
    removed = nested = protected = 0
    for index, document in enumerate(tree.documents):
        if exhaustive:
            deletes, subtrees, anchors = check_deletions(tree, expected, index, data)
            removed += deletes
            nested += subtrees
            protected += anchors
        for path, key, node in collections(document.root, expected[index]):
            try:
                check_target(tree, expected, index, path, key)
                check_target(tree, expected, index, path, key, style="block")
                if exhaustive and key == 0 and node.children:
                    appended = check_append(tree, expected, index, path, node)
                    count += appended
                    refused += not appended
            except Exception as exc:
                raise AssertionError((name, index, path, key)) from exc
            count += 1
            if not exhaustive:
                break
    assert tree.render() == data
    return count, refused, removed, nested, protected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="exercise every reachable collection")
    args = parser.parse_args()
    check_suite()
    seen = set()
    tasks = []
    for repo in REPOS:
        if repo != "suite":
            for name, data in verified(repo).items():
                if data.strip() and data not in seen:
                    seen.add(data)
                    tasks.append((repo + "/" + name, data, args.all))
    with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        results, refused, removed, nested, protected = zip(*pool.map(check_file, tasks))
    print(
        f"files={len(tasks)} edited_files={sum(bool(n) for n in results)} "
        f"additions={sum(results)} removals={sum(results)} byte_restorations={sum(results)} "
        f"protected_appends={sum(refused)}"
    )
    print(
        f"block_roundtrips={sum(results)} model_checks={len(tasks)} "
        f"rename_replace_rollbacks={sum(bool(n) for n in results)} comment_only=2"
    )
    assert len(tasks) == 1161
    if args.all:
        print(
            f"original_deletions={sum(removed)} subtrees={sum(nested)} "
            f"protected_anchors={sum(protected)}"
        )
        assert (sum(removed), sum(nested), sum(protected)) == (3344, 1268, 92)
        assert sum(bool(n) for n in results) == 1159
        assert sum(results) == 25490
    assert sum(refused) == (2 if args.all else 0)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable all checks")
    main()
