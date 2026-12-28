"""Check actual edits against the frozen, deduplicated configuration corpus."""

import argparse
import copy
import hashlib
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import groupby
from operator import itemgetter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "oracle")]

from fixtures import REPOS, verified

import justyaml

MARKER = 'updated: 雪 # "quoted"'


def paths(node, value, path=()):
    """Pair source nodes with typed paths, without traversing alias references."""
    if node.kind == "scalar":
        if not node.tag and not node.anchor:
            yield path, node
    elif node.kind == "seq":
        for i, child in enumerate(node.children):
            yield from paths(child, value[i], path + (i,))
    elif node.kind == "map":
        for i, (key, item) in enumerate(value.items()):
            if node.children[2 * i].kind == "scalar":
                yield from paths(node.children[2 * i + 1], item, path + (key,))


def check_quotes(tree, data, expected):
    findings = justyaml.audit(data)
    assert justyaml.audit(tree) == findings
    # Independently apply the public one-based coordinates in reverse order.
    lines = tree.text.split("\n")
    for warning in reversed(findings):
        line = lines[warning.line - 1]
        start = warning.column - 1
        end = start + len(warning.value)
        assert line[start:end] == warning.value
        lines[warning.line - 1] = line[:start] + '"' + warning.value + '"' + line[end:]
    edited = copy.copy(tree)
    assert edited.quote_legacy_booleans() == len(findings)
    assert edited.render() == "\n".join(lines).encode()
    assert edited.quote_legacy_booleans() == 0
    assert justyaml.load_all(edited.render()) == expected
    return len(findings)


def check_batches(tree, expected, options):
    """Change every eligible scalar at once per document, in reverse source order."""
    edited = copy.copy(tree)
    reference = copy.deepcopy(expected)
    for index, targets in groupby(options, key=itemgetter(0)):
        changes = []
        for number, (_, path, _) in enumerate(targets):
            value = f"{MARKER} {number}"
            changes.append((path, value))
            parent = reference
            full_path = (index, *path)
            for part in full_path[:-1]:
                parent = parent[part]
            parent[full_path[-1]] = value
        edited.set_many(reversed(changes), document=index)
    assert justyaml.load_all(edited) == justyaml.load_all(edited.render()) == reference


def check_file(task):
    name, data, exhaustive = task
    tree = justyaml.parse(data)
    # All four pinned sets are UTF-8 with LF breaks. Fail if this changes.
    assert tree.text.encode() == data, name
    expected = justyaml.load_all(data)
    assert justyaml.load_all(tree) == expected, name
    assert list(justyaml.events(tree)) == list(justyaml.events(data)), name
    quoted = check_quotes(tree, data, expected)
    options = [
        (index, path, node)
        for index, doc in enumerate(tree.documents)
        for path, node in paths(doc.root, expected[index])
    ]
    try:
        check_batches(tree, expected, options)
    except Exception as exc:
        raise AssertionError((name, "batch")) from exc
    batched = len(options)
    if options and not exhaustive:
        index = int.from_bytes(hashlib.sha256(data).digest(), "big") % len(options)
        options = [options[index]]
    for index, path, node in options:
        edited = copy.copy(tree)
        try:
            edited.set(path, MARKER, document=index)
            result = edited.render()
            assert result != data
            assert result.startswith(tree.text[: node.start].encode())
            assert result.endswith(tree.text[node.end :].encode())
            # Change only the target in the reference graph, including any
            # aliases to its parent. Restore it before testing the next path.
            parent = expected
            full_path = (index, *path)
            for part in full_path[:-1]:
                parent = parent[part]
            old = parent[full_path[-1]]
            parent[full_path[-1]] = MARKER
            assert justyaml.load_all(result) == expected
            parent[full_path[-1]] = old
        except Exception as exc:
            raise AssertionError((name, index, path)) from exc
    return len(options), quoted, batched


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all-values", action="store_true", help="test every eligible value")
    args = parser.parse_args()
    seen = set()
    tasks = []
    for repo in REPOS:
        if repo == "suite":
            continue
        for name, data in verified(repo).items():
            if data.strip() and data not in seen:
                seen.add(data)
                tasks.append((repo + "/" + name, data, args.all_values))
    workers = min(4, os.cpu_count() or 1)
    edited = values = quoted = changed = batched = 0
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, (count, words, batch) in enumerate(pool.map(check_file, tasks), 1):
            values += count
            batched += batch
            edited += bool(count)
            quoted += words
            changed += bool(words)
            if args.all_values and i % 100 == 0:
                print(f"files={i} edits={values}", flush=True)
    print(f"files={len(tasks)} quote_checks={len(tasks)} changed_files={changed} words={quoted}")
    print(f"edited_files={edited} no_eligible_value={len(tasks) - edited} edits={values}")
    print(f"batch_values={batched} stream_checks={len(tasks)}")
    # The corpus digests are pinned. A drop in eligible values warrants a review.
    assert (len(tasks), edited, changed, quoted) == (1161, 1157, 175, 175)
    assert values == (49144 if args.all_values else 1157)
    assert batched == 49144


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable all checks")
    main()
