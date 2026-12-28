"""Compare original bytes with the output of an actual CST parse and render."""
import hashlib

import justyaml
from fixtures import REPOS, verified

seen = set()
failed = []
for name in REPOS:
    if name == "suite":
        continue
    count = 0
    for path, data in verified(name).items():
        digest = hashlib.sha256(data).digest()
        if not data.strip() or digest in seen:
            continue
        seen.add(digest)
        count += 1
        try:
            tree = justyaml.parse(data)
            assert tree.documents or all(
                line.strip().startswith(b"#") for line in data.splitlines() if line.strip()
            )
            assert tree.render() == data
        except Exception as exc:
            print(name, path, repr(exc))
            failed.append(path)
    assert count > 0
    print(name, count)
print(f"byte-exact={len(seen)-len(failed)}/{len(seen)} unique nonempty inputs")
assert len(seen) >= 1000 and not failed
