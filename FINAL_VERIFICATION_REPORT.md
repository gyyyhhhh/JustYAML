# JustYAML Wave 2 verification report

**29 December 2026 · Local branch `feat/wave2` · Package version `0.1.0`**

The reference is `fb5445d151e043d74ba9b3e650d5221082dca179`, the commit tagged `v0.1.0`.
The trusted comparison tree matched all 79 files in that commit. The existing
tag still names that version. Use the local Wave 2 commit or the SHA-256
digests below to identify this build. Both wheels have the same filename.

## Changes by generation

| Generation | Commit | What changed | Tests | Statements / branches |
| --- | --- | --- | ---: | ---: |
| Reference | `fb5445d` | Published baseline | 775 | 1,773 / 684 |
| 7 | `35b4ddd` | Typed key lookup, NaN edits, indentation inference, query options and typed comparison values | 785 | 1,828 / 716 |
| 8 | `cf53a6e` | Separate source snapshots, patch planning and structural validation | 785 | 1,908 / 708 |
| 9 | `3c76e15` | Bounded shortcuts in the shared parser, resolver, serializer and offset mapping | 799 | 1,970 / 736 |
| 10 | `25d01a7` | Five compatibility checks, literal blocks, document edits, directory input and formatting | 899 | 2,184 / 812 |
| 11 | `d53bf9b` | Eight examples, type details, sharing, keyboard editing, visible highlighting and three theme settings | 900 | 2,184 / 812 |
| 12 | This report | Direct reader comparisons, installed and embedded documentation checks, benchmarks and delivery evidence | 900 | 2,184 / 812 |

The original 16 exports and 44 public names in `justyaml.emitter` are still
present. `CompatWarning` and `audit_compat` are new public exports. The
[guide](docs/TRADE_OFFS.md) covers migration checks and editing semantics.

The library grew from 14 modules and 2,582 physical lines to 19 modules and
3,324 lines. `emitter.py` went from 536 lines to 235. The longest module is
`scanner.py` at 327 lines. Ruff reports a maximum McCabe score of 6 across
Python in `src` and `web`. The maximum including tests and scripts is 7.

## Final checks

The complete run used 64-bit CPython 3.12.14 on Windows 11, Git Bash,
Ruff 0.17.8, mypy 2.5.0, pytest 9.2.0, coverage 7.18.1, Playwright 1.66.1
and Chromium 161.0.8219.4. Pinned test inputs were checked against their
digests. The 15 frozen files passed before and after the run. The frozen
manifest also matches the separate workspace lock byte for byte.

| Check | Observed result |
| --- | --- |
| Official YAML suite | 402 / 402. 308 event streams matched, 279 JSON references matched, 94 invalid cases were rejected |
| Python | 900 passed, 0 skipped. All 2,184 statements and 812 branches covered. No excluded lines, missing lines or partial branches |
| Static checks | Strict mypy passed on all 19 modules. Ruff formatting, lint and the separate complexity check passed |
| Expansion limits | All 10 Billion Laughs trials rejected. Slowest 0.5816 ms against a 5 ms limit |
| Fuzzing | Seed 697761, eight shards, 3,000,000 iterations, 530,816 accepted, 0 unhandled exceptions, crashes or hangs |
| Byte preservation | 1,161 distinct nonempty inputs from four pinned repositories rendered identically |
| Public observations | 86,593 cases, 0 differences in loading, parse results, rendering, events, audit and option handling |
| Direct readers | 91,593 cases, 0 differences in `load` or `iter_load`. In 10,485 cases the iterator yielded at least one document before failing. Both the prefix and error matched |
| Legacy CLI | 1,593 inputs in each of 3 modes, including 96 input errors. All 4,779 byte comparisons matched |
| Wheel and source archive | Source bytes and typing marker checked. Offline install in an empty environment, zero runtime dependencies, all CLI probes and 16 snippets passed |

The direct reader check reuses the original 86,593 cases and adds 5,000
multi-document streams. The two counts overlap. A separate probe compared
18,063 generated parser boundary cases, including the 2,048-item limit
and nesting around depth 100. All observations and resource-limit behavior
matched the baseline.

## Editing and serialization

| Workload | Observed result |
| --- | --- |
| Compatibility and formatting | 1,000 compatibility cases. Directory ordering and single-input restrictions passed. 1,497 loadable fixtures × 3 formats produced 4,491 typed round trips. Formatting each result again reproduced the same bytes |
| Literal text | 16,000 round trips across Unicode, blank lines, indentation, chomping and escaped fallbacks. Another 6,000 multiline cases matched both JustYAML and PyYAML 6.0.5 |
| Document edits | 306 loadable suite streams, 332 document removals and 306 append checks. The mixed-newline probe exercised 3,588 valid streams without a discrepancy |
| General serialization | 114,344 round trips per style, including every Unicode scalar in groups, 50,000 binary64 samples, 50,000 strings and 10,000 nested values per style |
| Scalar changes | All 1,161 quoting checks. 175 files changed. 49,144 independent scalar edits and the same 49,144 values in batches |
| Collections | 419 suite targets in each style. On real files, 25,490 additions, removals and byte restorations, 25,490 block round trips, 3,344 original deletions, 1,268 subtrees and 92 protected anchors |
| Replacements | 3,734 probes on 306 suite streams. 164,614 probes on real files, including 73,708 block replacements, 23,711 scalar replacements, 67,029 renames and 166 anchor protections |
| Transactions | 10,000 generated cases, 120,000 observations, 10,000 commits and 10,000 rollbacks |

Two appends to collections were deliberately refused because a new line
would alter an existing scalar. Four files lacked a scalar eligible for
the single-value edit test. Two comment-only files had no collection to
edit. These cases are counted explicitly in the logs.

## Browser and offline use

The locally served site passed under a subpath. The self-contained HTML
passed at desktop and mobile sizes, including all eight examples, the
keyboard controls, file input and drop in five encodings, exports, undo,
details, quoting and fragment recovery. Both palettes fit all 19 widths
from 320 to 1,920 pixels. Browser tests recorded zero external requests
and zero console or page errors. Sharing on the local site added no requests.

The embedded Pyodide worker used Python 3.12.7. It passed all 402 suite
cases, 1,161 byte-preserving round trips, 13 guide snippets and 3 README
snippets. The browser comparison uses PyYAML 6.0.2 from the pinned web
wheel. The desktop benchmark uses PyYAML 6.0.5.

The editor probe inserted 36 characters into each of six buffers of about
32,000 or 65,000 characters. It exercised many lines, one long scalar and
a long line of flow tokens. All 216 inserts matched the displayed text,
kept the same line-number nodes and generated 216 updates. Median frame
intervals were 16.7 ms. None exceeded 1.5 times the corresponding idle
median. The initial layout of the largest many-line buffer took 481.8 ms.
These timings describe one Chromium run on this machine.

## Interpreter matrix

Ten isolated copies ran the complete Python test suite with branch coverage,
then installed the wheel offline into fresh environments. Every run passed
all 900 tests, reported 100% statement and branch coverage with no exclusions
or skips, and passed the 16 documentation examples and CLI installation
checks. Each copy included the pure Python modules of PyYAML 6.0.5 for the
browser comparison tests only. The wheel installation ran separately
without that test dependency.

| CPython | Environments |
| --- | ---: |
| 3.10.20 | 2 |
| 3.11.16 | 1 |
| 3.12.10 and 3.12.14 | 2 |
| 3.13.15 | 2 |
| 3.14.11 | 1 |
| 3.15.3, standard and free-threaded | 2 |

## Paired timings

The table uses the first complete Gen 12 serializer-inclusive series.
The package and web sources were unchanged through packaging. The final
reader test and report were added after this timing run. Each pair used
the same interpreter, logical processor 10 and `PYTHONHASHSEED=0`. The
order was reference first, candidate first, reference first. Each cell is
the median of three per-process medians in milliseconds. The last column
is the reduction in elapsed time using unrounded samples.

| Workload | `fb5445d` ms | Wave 2 ms | Time saved |
| --- | ---: | ---: | ---: |
| Load 4,000 bytes | 1.424 | 1.065 | 25.2% |
| Load 1,000 integers in flow style | 2.838 | 1.296 | 54.3% |
| Load quoted text | 0.184 | 0.079 | 57.1% |
| `load_all`, 5,000 documents | 149.122 | 107.941 | 27.6% |
| `iter_load`, 5,000 documents | 149.428 | 104.159 | 30.3% |
| Block dump of the 4,000-byte fixture | 1.008 | 0.612 | 39.3% |
| Flow dump of the same value | 0.918 | 0.510 | 44.4% |
| Load the 100-job workflow | 2.548 | 2.161 | 15.2% |
| CLI audit in process | 3.061 | 2.591 | 15.4% |
| CLI quoting in process | 5.684 | 4.808 | 15.4% |
| Compare both loaders in Python | 24.741 | 23.830 | 3.7% |
| 100 sequential `set` calls | 264.917 | 215.126 | 18.8% |
| The same changes with `set_many` | 5.315 | 4.322 | 18.7% |

All 13 JustYAML medians decreased and all ten recorded output digests
matched across processes and versions. The two unchanged external controls
varied from 8.680 to 8.949 ms for PyYAML SafeLoader and from 13.810 to
13.774 ms for pure ruamel.yaml. Small differences, particularly the 3.7%
change in web comparison, should be interpreted with that noise in mind.
CLI timings exclude startup. Browser rendering is measured separately.

The two editing workflows still perform 101 and 2 parses respectively.
Both produce the same bytes. The editor still reparses every proposed change before
committing it. Over 200 loads the raw profiler count went from 1,687,602 to
798,202 calls, a 52.7% decrease. The counter sums code objects before
grouping because generated constructors can share a filename, line number
and name. The single-load traced allocation peak fell from 148,619 to
144,685 bytes. On the 5,000-document input, `load_all` peaked at 3,163,146
bytes in both builds. `iter_load` used 255,610 bytes in the reference and
255,666 bytes here, about 8.1% of the materialized peak.

## Earlier results and limits

- The first two generations addressed correctness and structure. They had
  mixed timing results, including a slower `iter_load`. The first Gen 9 run
  also measured a 2.5% regression in `set_many`. A subsequent key lookup
  change reduced the isolated batch timing by 6.9%. The completed Gen 9,
  10 and 11 runs improved every measured JustYAML workflow over the baseline.
- Isolated Gen 9 measurements included reductions of 30.8% for parsing,
  45.0% for a flat flow sequence, 53.4% for resolving integer nodes, 62.7%
  for quoted text, 36.7% and 42.7% for flow and block dumps and 99.4% for
  a long LF-only offset lookup. These are individual probes. The table
  above measures end-to-end behavior.
- An early mixed-stream probe found 19 rejected removals. Preserving
  document boundaries around exposed block scalars resolved those cases.
  An early 7,000-line browser fill timed out. The editor now batches large
  insertions and limits highlighted elements to the visible region.
- The first extended run stopped after the running shell script changed.
  A subsequent session ended during its WASM step. Their partial logs are
  retained separately from the uninterrupted final run.
- Existing formatting defaults remain unchanged. `--format` reconstructs
  values, expands aliases and drops comments. Document changes can refuse
  a new line that would change another scalar. Use a copy or a transaction
  when preparing related edits.
- Shared fragments contain recoverable YAML. Keep secrets out of links.
  The offline page copies only a fragment to avoid exposing a local path.
  Links require browser support for raw DEFLATE and have an 8,192-character
  cap. The editor accepts up to 65,536 UTF-16 code units.
- The wheel grew from 34,756 to 45,201 bytes. The standalone HTML grew
  from 18,774,796 to 18,808,333 bytes. No runtime dependency was added.
  These checks cover Windows and offline Chromium. Remote Actions, Pages
  deployment and release publication were outside this local delivery.

## Artifact integrity and reproduction

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| `dist/justyaml-0.1.0-py3-none-any.whl` | 45,201 | `d25662f41f0900648bd4e88202f9c48fbcc974c6b72dd122f87ad52be672daf7` |
| `dist/justyaml-0.1.0.tar.gz` | 47,445 | `42304d0e6ecdaee0b83812bfc4207b56c5538ba3076eb19b3d11244d1682de25` |
| `output/JustYAML.html` | 18,808,333 | `8668b03df6b3554aa5f52843c6842e0153ab2498c578b6ff3dc0993754504709` |
| `web/dist/justyaml.zip` | 42,484 | `cf16f64c11fc94a5162be27b9abfadf3aa92826b5d88dbea1bfb6ce3a7ebbf47` |
| `docs/assets/playground.png` | 85,724 | `2be44187e34c4327a8c8212b27e2c9fd994c3dd4270d54fd343f1176ab5b6b15` |

The delivery ZIP includes the Git tree, 14 static files, wheel, source
archive, offline page, screenshots and an evidence directory at
`output/verification/wave2/`. Check the top-level `SHA256SUMS` before
running the gate, which rebuilds outputs and captures new screenshots.
The adjacent recheck log records the independent extraction and rebuild.

With the pinned requirements, Ruff and Chromium available, run these
commands from the extracted root in Git Bash or Bash. The comparison
checkout must be trusted and have its own frozen gate outputs for timing.

```sh
sha256sum -c SHA256SUMS
sha256sum -c oracle/FROZEN_SHA256.txt
python output/verification/wave2/repack.py ../repeat.zip
bash scripts/verify_extended.sh ../wave2-base
python scripts/bench_editor.py
python scripts/rsi_fitness.py --before ../wave2-base --output output/fitness.json
sha256sum -c output/verification/wave2/artifacts.sha256
```

The archive contains `output/JustYAML-Wave2.patch` from `fb5445d`,
`output/JustYAML-incremental.patch` from `0d4c999` and
`output/JustYAML-RSI.patch` from `3d2657d`. Apply one matching patch to
a clean copy of its starting commit. The ZIP includes the source manifest
for each base, the final Git commit ID and the forward and reverse checks.
Repacking the same extracted inputs uses sorted entries and fixed metadata.
New logs and screenshots from another run may differ.
