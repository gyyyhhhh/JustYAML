"""Check every editable value in the suite and the real configuration corpus."""

import argparse
import copy
import os
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "oracle")]

from check_structures import VALUE, entries
from fixtures import REPOS, verified

import justyaml

NEW_KEY = "new_key_17"
PENDING = object()


def freeze(value):
    if isinstance(value, list):
        return tuple(freeze(item) for item in value)
    if isinstance(value, dict):
        return frozenset((key, freeze(item)) for key, item in value.items())
    return value


def rebuild(node, value, target, new, anchors):
    """Build the reference model from the old Python data and serialization order.

    The path selects a source occurrence. Aliases of an edited anchor follow
    the new value, while replacing an alias only detaches that occurrence.
    """
    if node.anchor:
        anchors[node.anchor] = PENDING
    if node is target:
        result = new
    elif node.kind == "alias":
        result = anchors[node.value]
    elif node.kind == "seq":
        result = [
            rebuild(n, item, target, new, anchors)
            for n, item in zip(node.children, value, strict=True)
        ]
    elif node.kind == "map":
        result = rebuild_mapping(node, value, target, new, anchors)
    else:
        result = value
    if node.anchor and anchors[node.anchor] is PENDING:
        anchors[node.anchor] = result
    return result


def rebuild_mapping(node, value, target, new, anchors):
    result = {}
    assert len(node.children) == 2 * len(value)
    for i, (key, item) in enumerate(dict(value).items()):
        name, child = node.children[2 * i : 2 * i + 2]
        updated = freeze(rebuild(name, key, target, new, anchors))
        result[updated] = rebuild(child, item, target, new, anchors)
    return result


def operations(tree, index, doc, values, suite):
    for path in [(), *entries(doc.root, values)]:
        node = tree.node(path, document=index)
        yield path, node, "block", VALUE
        if suite:
            yield path, node, "flow", VALUE
        if suite or node.kind in ("map", "seq"):
            yield path, node, "scalar", "ok"
        if path:
            parent = tree.node(path[:-1], document=index)
            if parent.kind == "map":
                pos = next(i for i, child in enumerate(parent.children) if child is node)
                yield path, parent.children[pos - 1], "rename", NEW_KEY


def apply(draft, index, path, op, value):
    if op == "rename":
        draft.rename(path, value, document=index)
        assert draft.exists(path[:-1] + (value,), document=index)
        assert not draft.exists(path, document=index)
    else:
        style = "block" if op == "block" else "flow"
        draft.replace(path, value, document=index, style=style)
        assert draft.get(path, document=index) == value


def trial(tree, values, index, path, node, op, value):
    draft = copy.copy(tree)
    try:
        apply(draft, index, path, op, value)
    except justyaml.YAMLError as error:
        assert draft.documents is tree.documents and draft.render() == tree.render()
        if error.reason == "Removing this anchor would change other values":
            return "anchor"
        assert node.tag and error.reason.startswith(
            ("Collection has an incompatible tag", "Invalid !!")
        )
        return "tag"
    expected = values.copy()
    expected[index] = rebuild(tree.documents[index].root, values[index], node, value, {})
    actual = justyaml.load_all(draft.render())
    assert actual == expected, (actual, expected)
    # Order and value types, including bool vs int, must agree too.
    assert repr(actual) == repr(expected), (actual, expected)
    return op


def check_stream(name, tree, suite):
    values = justyaml.load_all(tree)
    counts = Counter()
    for index, doc in enumerate(tree.documents):
        for path, node, op, value in operations(tree, index, doc, values[index], suite):
            try:
                counts[trial(tree, values, index, path, node, op, value)] += 1
            except Exception as error:
                raise AssertionError((name, index, path, op)) from error
    return counts


def check_suite():
    counts = Counter()
    streams = 0
    for name, data in verified("suite").items():
        if not name.endswith("/in.yaml"):
            continue
        try:
            tree = justyaml.parse(data, validate=True)
        except justyaml.YAMLError:
            # The frozen gate covers syntax failures and invalid values.
            continue
        streams += 1
        counts.update(check_stream(name, tree, True))
    print(f"suite_loadable={streams} operations={counts.total()} {dict(counts)}", flush=True)
    assert streams == 306
    assert counts == {
        "scalar": 1065,
        "flow": 1053,
        "block": 1053,
        "rename": 450,
        "anchor": 16,
        "tag": 97,
    }


def check_file(task):
    name, data = task
    return check_stream(name, justyaml.parse(data, validate=True), False)


def check_real():
    unique = {}
    for repo in REPOS:
        if repo != "suite":
            for name, data in verified(repo).items():
                if data.strip():
                    unique.setdefault(data, repo + "/" + name)
    counts = Counter()
    tasks = [(name, data) for data, name in unique.items()]
    with ProcessPoolExecutor(max_workers=min(4, os.cpu_count() or 1)) as pool:
        for result in pool.map(check_file, tasks):
            counts.update(result)
    print(f"real_files={len(tasks)} operations={counts.total()} {dict(counts)}", flush=True)
    assert len(tasks) == 1161
    assert counts == {"block": 73708, "scalar": 23711, "rename": 67029, "anchor": 166}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="also edit every real input")
    args = parser.parse_args()
    check_suite()
    if args.all:
        check_real()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable all checks")
    main()
