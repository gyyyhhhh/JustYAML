# JustYAML

Pure-Python, zero-dependency **YAML 1.2 Core** parser, byte-exact round-trip editor, and YAML 1.1 hazard auditor — **8.3× faster than PyYAML** in pure Python.

[![YAML test suite](https://img.shields.io/badge/yaml--test--suite-402%2F402-161614)](FINAL_VERIFICATION_REPORT.md)
[![Branch coverage](https://img.shields.io/badge/coverage-100%25%20branch-1d7a4c)](FINAL_VERIFICATION_REPORT.md)
[![Dependencies](https://img.shields.io/badge/dependencies-0-161614)](pyproject.toml)
[![Python](https://img.shields.io/badge/python-3.10--3.15-55544d)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-55544d)](LICENSE)

[**▶ Live WASM Playground**](https://gyyyhhhh.github.io/JustYAML/) · [**⚡ Try 5 YAML 1.1 Traps Live**](https://gyyyhhhh.github.io/JustYAML/#s=LYw_awJBFMT79ykGBYuQyJ2KxcMmTaok1hKCbO7Gy8K6t3m7K_jt3SIwzfz5zRJv_kacXj_e0a97FHMpw0fMkbj4QBnmGovdFZ9HWcxxofhKNf8-I9UQzsa_yly-JXByw_1czE8TTRsviXb1Ofs5ZkW33-1krOZK84pet50YA13mqNh0m_1L1zfJyIuroTRk9dNKAYztlS3YSqbd_EBt6eGgePpfRHelwiUvDw) · [Releases](https://github.com/gyyyhhhh/JustYAML/releases) · [Guide & Trade-offs](docs/TRADE_OFFS.md) · [Verification Report](FINAL_VERIFICATION_REPORT.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/playground-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/playground.png">
  <img alt="JustYAML offline browser playground comparing JustYAML 1.2 Core against PyYAML SafeLoader" src="docs/assets/playground.png">
</picture>

## Why JustYAML?

Most Python services still parse configs with PyYAML's YAML 1.1 `SafeLoader`, which silently rewrites values like `country: NO`, `on: [push]`, `0644`, `1:30`, and `2026-01-01` — and silently drops duplicate mapping keys.

| YAML input | PyYAML `SafeLoader` (1.1) | JustYAML (1.2 Core) | Hazard class |
| --- | --- | --- | --- |
| `country: NO` | `False` (`bool`) | `"NO"` (`str`) | `legacy_boolean` |
| `on: [push]` | `{True: ["push"]}` | `{"on": ["push"]}` | `legacy_boolean` |
| `mode: 0644` | `420` (octal `int`) | `644` (`int`) | `legacy_octal` |
| `duration: 1:30` | `90` (base-60 `int`) | `"1:30"` (`str`) | `sexagesimal` |
| `released: 2026-01-01` | `datetime.date(2026, 1, 1)` | `"2026-01-01"` (`str`) | `implicit_timestamp` |
| `a: 1` / `a: 2` | Silently keeps `2` | Raises `DuplicateKeyError` | Duplicate key |

> Scanning **1,497 real open-source configs** (`starter-workflows`, `awesome-compose`, `core`, `examples`), `justyaml --compat` caught **198 latent YAML 1.1 hazards across 185 files**. [Open a live 5-trap demo in your browser →](https://gyyyhhhh.github.io/JustYAML/#s=LYw_awJBFMT79ykGBYuQyJ2KxcMmTaok1hKCbO7Gy8K6t3m7K_jt3SIwzfz5zRJv_kacXj_e0a97FHMpw0fMkbj4QBnmGovdFZ9HWcxxofhKNf8-I9UQzsa_yly-JXByw_1czE8TTRsviXb1Ofs5ZkW33-1krOZK84pet50YA13mqNh0m_1L1zfJyIuroTRk9dNKAYztlS3YSqbd_EBt6eGgePpfRHelwiUvDw)

### Comparison with Python YAML libraries

| Capability | **JustYAML** | PyYAML (`SafeLoader`) | `ruamel.yaml` (pure) | StrictYAML |
| --- | :---: | :---: | :---: | :---: |
| **YAML 1.2 Core (`402/402` official suite)** | **Yes** | No (1.1) | Partial | Subset only |
| **Pure-Python 4 KB load (paired median)** | **1.07 ms (8.3×)** | 8.81 ms (1.0×) | 13.79 ms (0.6×) | Slower |
| **Rejects duplicate keys by default** | **Yes** | No | Optional | Yes |
| **Byte-exact edits (comments, CRLF, BOM)** | **Yes (atomic)** | No | Re-emits tree | Re-emits tree |
| **YAML 1.1 hazard audit & atomic `--quote`** | **Built-in (5 rules)** | No | No | No |
| **Billion Laughs / alias-bomb defense** | **< 0.6 ms** | Vulnerable* | Partial | Disallows aliases |
| **Runtime dependencies** | **0** | 0 | 0–1 | 1+ |
| **Offline WASM browser playground** | **Yes (0 requests)** | No | No | No |

<sub>\* Standard `yaml.safe_load` expands shared aliases without a logical node budget; C-extension `CSafeLoader` is faster than pure Python but implements YAML 1.1 and requires native LibYAML binaries. Full paired benchmark methodology and raw numbers are in [FINAL_VERIFICATION_REPORT.md](FINAL_VERIFICATION_REPORT.md).</sub>

## Install

Requires Python 3.10+ with **zero runtime dependencies**:

```sh
python -m pip install --no-deps https://github.com/gyyyhhhh/JustYAML/releases/download/v0.1.0-wave2.1/justyaml-0.1.0-py3-none-any.whl
```

Or install from a local checkout:

```sh
python -m pip install --no-deps .
```

Or download the self-contained offline [`JustYAML.html`](https://github.com/gyyyhhhh/JustYAML/releases/latest) and open it directly in any browser with zero network access.

## Quick start

### 1. Parse safely & audit all 5 YAML 1.1 hazards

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

Pass `checks={"legacy_octal", "implicit_timestamp"}` to run specific rules. `audit()` and `--quote` remain focused on legacy boolean words.

### 2. Edit configs in place without touching comments, indentation, or CRLF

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

Every edit reparses and verifies the candidate before committing — failed edits leave the stream untouched. `add` and `replace` infer surrounding indentation automatically; UTF-8/UTF-16/UTF-32 encodings, BOMs, and mixed line endings survive intact.

### 3. Multi-document streams & readable literal blocks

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

## CLI, Pre-commit & GitHub Actions

### Command line

```sh
python -m justyaml --compat --json .github/workflows manifests   # scan directories for 5 YAML 1.1 hazards
python -m justyaml --quote --diff workflow.yml                   # preview boolean quoting as unified diff
python -m justyaml --quote --in-place workflow.yml               # atomically quote ambiguous booleans
python -m justyaml --validate config.yml                         # strict YAML 1.2 Core validation
python -m justyaml --to-json config.yml                          # convert to strict JSON
python -m justyaml --format --indent 2 --multiline block in.json # format as clean block YAML
```

Directory scans traverse `.yml`/`.yaml` files in lexical order (including `.github/workflows`, skipping nested `.git` and symlinks). Exit codes: `0` clean, `1` findings/pending diff, `2` syntax/duplicate-key/I/O error.

### GitHub Actions (zero setup, PR inline annotations)

```yaml
- uses: gyyyhhhh/JustYAML@v0.1.0-wave2.1
  with:
    paths: .github/workflows manifests
    mode: compat            # compat | audit | validate
    fail-on-findings: true  # syntax and duplicate-key errors always fail
```

Reports findings and syntax errors directly as inline PR annotations and writes a Markdown job summary, exposing `files-checked`, `findings-count`, and `errors-count` outputs.

### Pre-commit hook

Add to `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/gyyyhhhh/JustYAML
    rev: v0.1.0-wave2.1
    hooks:
      - id: justyaml-compat    # or justyaml-validate / justyaml-quote
```

## Verification & Performance

Every release is checked against a 15-file SHA-256 frozen gate (`oracle/FROZEN_SHA256.txt`) across CPython **3.10–3.15** (including free-threaded `3.15t`) and offline Pyodide WASM:

| Metric | Verified result |
| --- | --- |
| Official `yaml-test-suite` | **402 / 402** (308 event streams, 279 JSON refs, 94 invalid rejected) |
| Test suite & coverage | **902+ passed**, **0 skipped**, **100.00%** statement & branch coverage (0 excluded) |
| Static analysis | `mypy --strict` across all 19 modules; Ruff clean; `C901 ≤ 6` in `src` & `web` |
| Security & fuzzing | 10/10 Billion Laughs rejected (**0.58 ms** worst); **3,000,000** fuzz runs, 0 crashes |
| Byte-exact round-trips | **1,161 / 1,161** real configurations; **164,614** replacement & **49,144** scalar edits |
| Pure-Python speed (4 KB) | **1.065 ms** vs PyYAML SafeLoader **8.81 ms** (**8.3×**) & ruamel pure **13.79 ms** (**13×**) |
| Browser & WASM | 8 examples, 19 widths (320–1920 px), light & dark themes, `#s=` sharing, 0 external requests |

Run the full frozen gate locally:

```sh
sha256sum -c oracle/FROZEN_SHA256.txt && bash oracle/verify_all.sh
```

See [docs/TRADE_OFFS.md](docs/TRADE_OFFS.md) for API semantics and design trade-offs, and [FINAL_VERIFICATION_REPORT.md](FINAL_VERIFICATION_REPORT.md) for complete paired benchmark logs and SHA-256 digests.

## License

[MIT](LICENSE)
