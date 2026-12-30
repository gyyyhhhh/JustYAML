# JustYAML

Read YAML 1.2 Core values, audit YAML 1.1 compatibility and edit configuration files without rewriting untouched lines. JustYAML runs on Python 3.10+ with **zero runtime dependencies**.

[![YAML test suite](https://img.shields.io/badge/yaml--test--suite-402%2F402-161614)](FINAL_VERIFICATION_REPORT.md)
[![Branch coverage](https://img.shields.io/badge/coverage-100%25%20branch-1d7a4c)](FINAL_VERIFICATION_REPORT.md)
[![Dependencies](https://img.shields.io/badge/dependencies-0-161614)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-55544d)](LICENSE)

[Live playground](https://gyyyhhhh.github.io/JustYAML/) · [Releases](https://github.com/gyyyhhhh/JustYAML/releases) · [Guide and trade-offs](docs/TRADE_OFFS.md) · [Verification report](FINAL_VERIFICATION_REPORT.md)

![JustYAML Playground showing the three paths where PyYAML reads NO, yes and on as booleans](docs/assets/playground.png)

## Try it

Open the [live browser playground](https://gyyyhhhh.github.io/JustYAML/) (or download the self-contained offline `JustYAML.html` from [Releases](https://github.com/gyyyhhhh/JustYAML/releases/tag/v0.1.0-wave2)). The comparison runs locally in a Pyodide Web Worker with zero external requests — try the **Types** example to see why a date and a string can look identical in JSON, switch light/dark themes, share snapshots via `#s=` URL fragments, or copy differences as Markdown/JSON.

Install the pure-Python wheel from the [`v0.1.0-wave2` release](https://github.com/gyyyhhhh/JustYAML/releases/tag/v0.1.0-wave2) or directly from a checkout (package metadata remains `0.1.0` under the frozen release contract; pass `--force-reinstall` if upgrading from the earlier `v0.1.0` build):

```sh
python -m pip install --no-deps https://github.com/gyyyhhhh/JustYAML/releases/download/v0.1.0-wave2/justyaml-0.1.0-py3-none-any.whl
```

Or install directly from this repository:

```sh
python -m pip install --no-deps .
```

## Find values that change meaning

```python
import justyaml as yaml

source = "country: NO\nmode: 0644\nduration: 1:30\ndate: 2026-01-01\n"
assert yaml.load(source)["country"] == "NO"
assert [(w.kind, w.line) for w in yaml.audit_compat(source)] == [
    ("legacy_boolean", 1),
    ("legacy_octal", 2),
    ("sexagesimal", 3),
    ("implicit_timestamp", 4),
]
assert yaml.audit_compat("<<: {port: 80}")[0].kind == "merge_key"
```

For a focused report, pass `checks={"legacy_octal", "implicit_timestamp"}`. The original `audit()` and `--quote` cover ambiguous boolean words only. Review numeric, date and merge findings against the intended consumer.

## Edit an existing file

```python
import justyaml as yaml

raw = b"# service\r\nserver:\r\n    port: 80  # public\r\n    timeout: 4.0\r\n"
tree = yaml.parse(raw, validate=True)
assert type(tree.get(("server", "timeout"), preserve_floats=True)) is float

with tree.transaction() as draft:
    draft.set(("server", "port"), 443)
    draft.add(("server", "tls"), {"cert": "a.pem"}, style="block")

assert tree.render() == (
    raw.replace(b"80", b"443") + b"    tls:\r\n        cert: a.pem\r\n"
)
```

`add` and `replace` infer the surrounding indentation or accept an explicit `indent`. Use `set_many` to replace independent scalars with one reparse. A failed edit leaves the current snapshot intact. Byte input retains its UTF-8, UTF-16 or UTF-32 encoding, byte order mark and surrounding line endings.

## Work with multiple documents

```python
import justyaml as yaml

tree = yaml.parse("# deployment\n")
tree.append_document({"name": "api"})
tree.append_document({"name": "worker"})
assert [item["name"] for item in yaml.iter_load(tree)] == ["api", "worker"]
tree.remove_document(0)
assert yaml.load(tree) == {"name": "worker"}

text = yaml.dump({"run": "build\ntest\n"}, style="block", multiline="block")
assert text == "run: |\n  build\n  test\n"
```

For a single read of many documents, `iter_load(raw)` resolves each document on demand. The input buffer stays in memory. Choose `events` to inspect anchors, tags and scalar styles. Choose `load_all` when all values are needed together.

## Use the CLI

```sh
python -m justyaml --compat --json .github/workflows manifests
python -m justyaml --quote --diff workflow.yml
python -m justyaml --quote --in-place workflow.yml
python -m justyaml --validate config.yml
python -m justyaml --events config.yml
python -m justyaml --to-json config.yml
python -m justyaml --format --indent 4 --multiline block --sort-keys config.json
```

Audit, validation, diff and in-place quoting accept directories. Scans visit regular `.yml` and `.yaml` files in lexical order, include `.github` and skip nested `.git` directories and links. With no path the CLI reads stdin. Exit statuses are `0` for success, `1` for findings or a pending diff and `2` for errors.

`--format` writes a fresh UTF-8 block stream. It expands aliases and discards comments. For a small change where source details matter, use the editing API or preview a quote diff. The [guide](docs/TRADE_OFFS.md) explains document boundaries, duplicate keys, resource limits and Python's numeric key collisions.

## Build and verify

With the tools in `oracle/requirements.txt`, Ruff, Git Bash or Bash, and Chromium installed, run the frozen gate. It verifies the pinned inputs and builds the wheel, source distribution, `web/dist/` site and standalone HTML.

```sh
sha256sum -c oracle/FROZEN_SHA256.txt && bash oracle/verify_all.sh
bash scripts/verify_extended.sh ../trusted-baseline
```

The second command adds full edit checks and differential tests against a trusted prior checkout. Omit the path to run without a comparison. Both builds execute local Python code.

| Check | Wave 2 result |
| --- | --- |
| Official YAML test suite | 402 / 402, including 94 rejected inputs |
| Python tests | 900 passed, 0 skipped, 100% statement and branch coverage |
| Static checks | 19 typed modules, strict mypy and Ruff, complexity ≤ 6 in `src` and `web` |
| Source preservation | 1,161 / 1,161 distinct nonempty configurations round-trip byte for byte |
| Compatibility with `fb5445d` | 86,593 comparison cases and 4,779 CLI comparisons, zero mismatches |
| Direct and streaming reads | 91,593 paired cases, including 5,000 additional streams and checks of output before an error |
| New features | 16,000 literal round trips, 4,491 format round trips and 1,000 audit cases |
| Browser | Eight examples, 19 widths in light and dark, offline Pyodide and a locally served Pages build |

The [verification report](FINAL_VERIFICATION_REPORT.md) includes the paired performance measurements, test conditions, remaining limits and rebuild instructions.

## License

[MIT](LICENSE)
