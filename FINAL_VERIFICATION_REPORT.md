# JustYAML 0.1.0 verification

**Passed locally on 2026-12-28.** A clean clone of the implementation commit
passed the frozen gate, followed by an offline browser check and a wheel
installation in a fresh virtual environment. Only this report was added after
the recorded build. No release was published.

| Check | Result | Scope |
| --- | --- | --- |
| YAML test suite | 402 of 402 passed | `data-2022-01-17` at `6e6c296ae9c9d2d5c4134b4b64d01b29ac19ff6f` |
| Tests and coverage | 456 passed, zero skips | 856 statements and 364 branches covered, zero exclusions |
| Alias expansion | 10 rejections, worst 1.0233 ms | Frozen input, 5 ms ceiling |
| Unchanged files | 1,161 of 1,161 byte-exact | Distinct nonempty files across four pinned repositories |
| Randomized parsing | 3,000,000 iterations | No unhandled exceptions, crashes or hangs |
| Distribution | Wheel and source archive built | Wheel has no runtime dependencies and contains `py.typed` |
| Playground | Both browser checks passed | Chromium at 1440×900 and 390×844, including the offline HTML |

## Reproduce

Use a clean checkout with Git Bash or Bash and an activated Python 3.12
virtual environment. The first run needs network access to retrieve pinned
inputs, browser assets and development dependencies. This run reused local
copies of the archives and Chromium. The fixture step checked the input and
asset digests again.

```bash
python -m pip install -r oracle/requirements.txt
python -m playwright install chromium --only-shell
sha256sum -c oracle/FROZEN_SHA256.txt && bash oracle/verify_all.sh
python scripts/check_standalone.py
```

On this Windows host the bundled Node process exited while starting the
Playwright driver. The successful run set `PLAYWRIGHT_NODEJS_PATH` to the
installed Node executable. Chromium was located via `PLAYWRIGHT_BROWSERS_PATH`.
The frozen manifest matched the independent baseline before execution.
All its entries passed the checksum checks before and after the run.

```text
commit=e4a7bbb014e2d9340c3fc7ce36471eec904fc53a status=clean manifest=C8B474352F0C2D2AB3C3C891FB75BD3CF8961B64C4D7E082AC29748A74A0F938
Python 3.12.14
v24.14.0
git version 2.53.0.windows.2
Windows-11-10.0.26300-SP0
```

## Results and interpretation

The positive suite cases compare the complete event stream and unchanged
rendering. Cases with an applicable JSON reference also compare the typed
objects. Negative cases require rejection by both event parsing and loading.
Passing this snapshot does not establish every possible YAML behavior.

The real-file check parses and renders unchanged configurations from GitHub
Actions, Kubernetes, Docker Compose and Home Assistant. Separate editor tests
cover targeted replacements, comments, encodings, line endings and failed
edits. The randomized test exercises `load_all` with deterministic shard seeds.
The alias timing and benchmark measurements apply to this host and workload.

The benchmark verifies equal Python results for the same generated services
configuration, then times pure-Python loaders. Each reported time is per load.
The browser comparison uses the separate PyYAML wheel bundled for Pyodide.
See [API choices and limits](docs/TRADE_OFFS.md) for the differences between
the editor, the loader and the playground.

### Frozen gate output

The following excerpts preserve the commands, elapsed seconds and exit codes
from `oracle/gate.py`. The fixture counts precede deduplication.

```text
$ python oracle/fixtures.py
suite 1180
starter-workflows 174
examples 42
awesome-compose 39
core 936
pyyaml-6.0.2-cp312-cp312-pyodide_2024_0_wasm32.whl 119989
pyodide.js 14913
pyodide.asm.js 1255688
pyodide.asm.wasm 10105545
python_stdlib.zip 2360737
pyodide-lock.json 112205
exit=0 seconds=0.624
$ python -m pytest --cov=justyaml --cov-branch --cov-fail-under=100 --cov-report=term-missing --cov-report=json:.cache/coverage.json --junitxml=.cache/tests.xml -q
........................................................................ [ 15%]
........................................................................ [ 31%]
........................................................................ [ 47%]
........................................................................ [ 63%]
........................................................................ [ 78%]
........................................................................ [ 94%]
........................                                                 [100%]
=============================== tests coverage ================================
______________ coverage: platform win32, python 3.12.14-final-0 _______________

Name                       Stmts   Miss Branch BrPart  Cover   Missing
----------------------------------------------------------------------
src\justyaml\__init__.py      30      0      6      0   100%
src\justyaml\block.py         60      0     28      0   100%
src\justyaml\emitter.py      127      0     66      0   100%
src\justyaml\flow.py          90      0     44      0   100%
src\justyaml\model.py         48      0      8      0   100%
src\justyaml\parser.py       154      0     70      0   100%
src\justyaml\resolver.py     126      0     60      0   100%
src\justyaml\scanner.py      221      0     82      0   100%
----------------------------------------------------------------------
TOTAL                        856      0    364      0   100%
Coverage JSON written to file .cache/coverage.json
Required test coverage of 100% reached. Total coverage: 100.00%
456 passed in 1.39s
exit=0 seconds=2.099
official=402 valid_events=308 json_streams=279 rejected=94 skipped=0
$ python -m mypy --strict src/justyaml
Success: no issues found in 8 source files
exit=0 seconds=1.221
$ python oracle/limits.py
Billion Laughs rejected=10 worst_ms=1.0233 limit_ms=5
exit=0 seconds=0.165
$ python oracle/roundtrip.py
starter-workflows 174
examples 42
awesome-compose 39
core 906
byte-exact=1161/1161 unique nonempty inputs
exit=0 seconds=1.205
$ python oracle/fuzz.py
iterations 500000
iterations 1000000
iterations 1500000
iterations 2000000
iterations 2500000
iterations 3000000
seed=697761 shards=8 iterations=3000000 accepted=530816 max_ms=9.783 unhandled=0 crashes=0 hangs=0
exit=0 seconds=33.252
$ python oracle/bench.py
JustYAML bytes=4000 median_ms=3.372 best_ms=3.257 repeats=7 batch=5
PyYAML SafeLoader bytes=4000 median_ms=8.010 best_ms=7.694 repeats=7 batch=5
ruamel.yaml safe pure bytes=4000 median_ms=13.181 best_ms=12.712 repeats=7 batch=5
exit=0 seconds=1.138
$ python oracle/package_check.py
* Getting build dependencies for sdist...
* Building sdist...
* Building wheel from sdist
* Getting build dependencies for wheel...
* Building wheel...
Successfully built justyaml-0.1.0.tar.gz and justyaml-0.1.0-py3-none-any.whl
justyaml-0.1.0-py3-none-any.whl 16878 bytes
justyaml-0.1.0.tar.gz 15261 bytes
exit=0 seconds=2.669
$ python scripts/build_web.py
static_files=12 standalone_bytes=18709606
exit=0 seconds=0.644
$ python oracle/browser.py
Chromium 1440x900 comparison=ok events=ok recovery=ok errors=0
Chromium 390x844 comparison=ok events=ok recovery=ok errors=0
exit=0 seconds=7.260
ALL GATES PASSED
```

### Gate total and offline browser run

The first line covers the full checksum and verification command. The remaining
lines come from `python scripts/check_standalone.py`. That check opens the built
file with networking disabled. It covers the example changes, highlighting,
large integers, keyboard execution, Unicode downloads, reset and dialogs.

```text
gate_exit=0 seconds=51.006
Chromium 1440x900 offline=ok examples=ok editor=ok dialogs=ok layout=ok download=ok external=0 errors=0
Chromium 390x844 offline=ok examples=ok editor=ok dialogs=ok layout=ok download=ok external=0 errors=0
standalone_exit=0 seconds=7.596
```

### Additional interpreter runs

These tests used separate virtual environments and a writable pytest cache.
Only the Python tests and coverage checks were repeated across versions.

```bash
python -m pytest -o cache_dir=.cache/pytest --cov=justyaml --cov-branch --cov-fail-under=100 --cov-report=term-missing -q
```

```text
Python 3.10.20
456 passed in 1.35s
exit=0 seconds=2.481
Python 3.12.14
456 passed in 0.94s
exit=0 seconds=2.038
Python 3.13.15
456 passed in 1.00s
exit=0 seconds=2.010
```

### Offline wheel installation

A fresh virtual environment installed the wheel without contacting an index.
An isolated Python process checked its import path, dependency metadata,
typing marker, module bytes and the documentation in the source archive.
It executed the Python example from `docs/TRADE_OFFS.md`. The measured time
includes environment creation, installation and checks.

```sh
python -m venv .cache/wheel-smoke
.cache/wheel-smoke/Scripts/python.exe -I -m pip install --no-index --no-deps dist/justyaml-0.1.0-py3-none-any.whl
```

```text
Successfully installed justyaml-0.1.0
installed=0.1.0 dependencies=0 py.typed=ok wheel_sources=ok sdist_docs=ok doc_examples=1
smoke_exit=0 seconds=12.218
```

### SHA-256 of the verified files

```text
81930be32d2e5f51d548b9e61f3cd7b28e68820a4af2811769dd4579b8c06a88  dist/justyaml-0.1.0-py3-none-any.whl
eb2a80e9cc12c01145ad385a60efbfb475a8d4902fca02e986cbfb36e681c848  dist/justyaml-0.1.0.tar.gz
4ea478496bc2277bfbdf99703ce62102acde7dff987247a41b78c0b0c4c9ef65  output/JustYAML.html
```
