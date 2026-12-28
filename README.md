# JustYAML

**YAML 1.2 Core parser, source-preserving editor, and YAML 1.1 footgun auditor — pure Python, zero dependencies.**

[![Release Gate](https://github.com/gyyyhhhh/JustYAML/actions/workflows/release-gate.yml/badge.svg)](https://github.com/gyyyhhhh/JustYAML/actions/workflows/release-gate.yml)
[![YAML 1.2 Suite](https://img.shields.io/badge/yaml--test--suite-402%2F402-161614)](FINAL_VERIFICATION_REPORT.md)
[![Coverage](https://img.shields.io/badge/coverage-100%25%20branch-1d7a4c)](FINAL_VERIFICATION_REPORT.md)
[![Dependencies](https://img.shields.io/badge/dependencies-0-161614)](pyproject.toml)
[![Python](https://img.shields.io/badge/python-3.10%20%E2%80%93%203.15-161614)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-55544d)](LICENSE)

[**Live Playground (WASM)**](https://gyyyhhhh.github.io/JustYAML/) · [**Usage & Trade-offs**](docs/TRADE_OFFS.md) · [**Verification Report**](FINAL_VERIFICATION_REPORT.md) · [**v0.1.0 Release & Offline HTML**](https://github.com/gyyyhhhh/JustYAML/releases/latest)

---

<p align="center">
  <a href="https://gyyyhhhh.github.io/JustYAML/">
    <img src="docs/assets/playground.png" alt="JustYAML vs PyYAML interactive playground comparing YAML 1.2 Core and YAML 1.1 SafeLoader" width="100%">
  </a>
</p>

<p align="center">
  <em>Compare JustYAML and PyYAML locally in your browser — <a href="https://gyyyhhhh.github.io/JustYAML/">open the live playground</a> or download the single-file offline <code>JustYAML.html</code> from <a href="https://github.com/gyyyhhhh/JustYAML/releases/latest">Releases</a>.</em>
</p>

## Why JustYAML

Most Python YAML pipelines still silently inherit **YAML 1.1** edge cases and lose formatting whenever a config file is edited programmatically:

- **`NO`, `yes`, `on`, `off` become booleans** under `PyYAML`'s `SafeLoader` (the classic *Norway problem* and GitHub Actions `on:` key bug).
- **Duplicate mapping keys are silently overwritten** instead of rejected.
- **Editing a single value rewrites the whole file**, stripping comments, quotes, key order, BOMs, and CRLF line endings.
- **Unbounded alias graphs** can expand exponentially in memory (*Billion Laughs*).

JustYAML implements the **YAML 1.2.2 Core schema** clean-room in pure Python with zero runtime dependencies:

```python
import justyaml as yaml

source = b"\xef\xbb\xbf# GitHub Actions\r\non: [push, pull_request]\r\nenv:\r\n  COUNTRY: NO  # keep comment\r\n"

# 1. Safe YAML 1.2 Core loading — 'on' and 'NO' stay strings, duplicate keys raise
data = yaml.load(source)
assert data["on"] == ["push", "pull_request"]
assert data["env"]["COUNTRY"] == "NO"

# 2. Byte-exact edits — comments, quotes, BOM, UTF-8/16/32 and CRLF survive untouched
tree = yaml.parse(source, validate=True)
with tree.transaction() as draft:
    draft.set(("env", "COUNTRY"), "SE")
    draft.add(("env", "TIMEOUT"), 30)
    draft.quote_legacy_booleans()

assert tree.render() == (
    b'\xef\xbb\xbf# GitHub Actions\r\n"on": [push, pull_request]\r\n'
    b"env:\r\n  COUNTRY: SE  # keep comment\r\n  TIMEOUT: 30\r\n"
)
```

## Comparison

| Capability | JustYAML 0.1.0 | PyYAML (`SafeLoader`) | `ruamel.yaml` (pure) |
| --- | --- | --- | --- |
| YAML 1.2 Core (`NO`, `on`, `yes` stay strings) | Yes | No (YAML 1.1) | Partial (1.2 + compat) |
| Rejects duplicate keys by default | Yes (`DuplicateKeyError`) | No (silent overwrite) | Yes |
| Byte-exact edits preserving comments, BOM & CRLF | Yes (atomic splice) | No | Round-trip rewrite |
| Bounded alias expansion (Billion Laughs) | Yes (`< 1 ms` rejection) | No | No |
| Runtime dependencies | **0** (stdlib only) | 0 (or C `libyaml`) | 1 (`ruamel.yaml.clib` opt.) |
| Pure-Python 4 KB config load (local median) | **1.36 ms** (`1.27 ms` paired) | 8.57 ms (6.3× slower) | 13.97 ms (10.2× slower) |
| `yaml-test-suite` (`data-2022-01-17`) | **402 / 402** | Partial (1.1) | Partial |

> **Honest trade-offs:** JustYAML is pure Python. For multi-megabyte batch loads where YAML 1.1 semantics are acceptable, a compiled C binding such as PyYAML's `CSafeLoader` will be faster. If an existing pipeline depends on YAML 1.1 `<<` merge keys or unquoted `yes`/`no` booleans, stay on PyYAML or audit first with `python -m justyaml`. See [docs/TRADE_OFFS.md](docs/TRADE_OFFS.md).

## Installation

Requires **Python 3.10+** with zero third-party dependencies.

Install directly from GitHub:

```bash
pip install "git+https://github.com/gyyyhhhh/JustYAML.git@v0.1.0"
```

Or download the pure-Python wheel from the [latest Release](https://github.com/gyyyhhhh/JustYAML/releases/latest):

```bash
pip install justyaml-0.1.0-py3-none-any.whl
```

## Quickstart

### 1. Safe loading & low-memory streaming

```python
import justyaml as yaml

doc = yaml.load("port: 8080\nregion: NO\n")          # {'port': 8080, 'region': 'NO'}
docs = yaml.load_all("---\na: 1\n---\nb: 2\n")       # [{'a': 1}, {'b': 2}]

# Stream large multi-document files without holding previous documents in memory
# (91.9% lower peak Python allocations on 5,000 documents: 256 KiB vs 3.16 MiB)
for item in yaml.iter_load(b"---\njob: build\n---\njob: test\n"):
    print(item["job"])
```

### 2. Source-preserving edits, block output & transactions

```python
import justyaml as yaml

tree = yaml.parse("service:\n  port: 80  # public\n  debug: false\n", validate=True)

# Fast targeted reads without resolving the whole document
assert tree.exists(("service", "port"))
assert tree.get(("service", "port")) == 80

# Atomic batch edits, block-style insertion, in-place replace & key rename
with tree.transaction() as draft:
    draft.set(("service", "port"), 443)
    draft.add(("service", "limits"), {"retries": 3, "timeout": 30}, style="block")
    draft.rename(("service", "debug"), "verbose")
    draft.replace(("service", "verbose"), True)

# Emit flow or readable block YAML with strict output & cycle budgets
print(yaml.dump({"on": ["push"], "retries": 3}, style="block"))
```

Every edit reparses and validates before committing — any type conflict, duplicate key, dangling alias, or size-limit overflow rolls back atomically and leaves the original bytes intact.

### 3. CLI: audit, diff, quote & convert

Zero setup — run directly with `python -m justyaml`:

```bash
# Audit workflows or directories for YAML 1.1 boolean traps (exit 0 clean, 1 findings, 2 error)
python -m justyaml .github/workflows/*.yml

# Machine-readable JSON report for CI pipelines
python -m justyaml --json workflow.yml

# Preview unified diff before quoting ambiguous words
python -m justyaml --diff workflow.yml

# Atomically quote ambiguous words in place (preserves encoding, BOM & line endings)
python -m justyaml --quote --in-place workflow.yml

# Validate YAML 1.2 Core, emit official parser events, or convert safely to JSON
python -m justyaml --validate config.yml
python -m justyaml --events config.yml
python -m justyaml --to-json config.yml
```

## Verification & Numbers

All gates are reproducible from a clean checkout with pinned upstream inputs and read-only digest verification:

```bash
sha256sum -c oracle/FROZEN_SHA256.txt && bash oracle/verify_all.sh
```

| Verification Gate | Result |
| --- | --- |
| `yaml-test-suite` (`data-2022-01-17`) | **402 / 402** (308 event streams, 279 JSON refs, 94 rejections) |
| Unit & contract suite (`pytest`) | **775 passed, 0 skipped** — **1,773 stmts / 684 branches = 100.00% coverage** (0 excluded) |
| Static typing & complexity | `mypy --strict` across all 14 modules; `ruff` format, lint & `C901 ≤ 7` clean |
| Real-world byte-exact round-trip | **1,161 / 1,161** configs (GitHub Actions, Kubernetes, Docker Compose, Home Assistant) |
| Corpus mutation & structural edits | **49,144** scalar edits, **25,490 × 2** add/remove cycles, **164,614** replace/rename trials, **10,000** transactions |
| Seeded fuzzing & DoS bounds | **3,000,000** fuzz inputs (0 crashes, unhandled errors, or hangs); Billion Laughs **0.59 ms** (`< 5 ms` ceiling) |
| Typed value round-trips | **114,344 × 2** (flow & block), covering all **1,112,064** Unicode scalar values |
| Interpreter matrix | Verified on CPython **3.10, 3.11, 3.12, 3.13, 3.14, 3.15 & 3.15t (free-threaded)** + **Pyodide WASM** |
| Offline browser playground | Chromium `1440×900`, `390×844` & 19 viewport widths (`320–1920 px`), **0 external requests, 0 console errors** |

Full methodology, raw measurements, caveats, and artifact SHA-256 digests are recorded in [FINAL_VERIFICATION_REPORT.md](FINAL_VERIFICATION_REPORT.md).

## License

[MIT](LICENSE)
