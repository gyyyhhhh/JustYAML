# JustYAML 0.1.0 verification record

Verified on Windows on 28 December 2026. This revision on `feat/v0.1-sprint`
builds directly on the Gen 6 candidate (`b99eca0`) with a refactored offline
playground interface (`web/index.html`, `web/style.css`, `web/app.js`) and
fresh end-to-end verification.
The original uncommitted implementation was preserved in `0d4c999d5ae747a62176ee1f958d10a3d19bd086`.
The main branch, README, packaging metadata, release workflow, frozen
checks and their digest manifest were left unchanged. Nothing was published.

**Both the frozen and extended checks passed.** All 775 tests passed with
1,773 statements and 684 branches covered, zero exclusions and zero skips.
The remaining measurement caveats are the variable wall-clock peaks in fuzz
runs and intermittent Windows process faults in earlier benchmark attempts.
Neither a consistent sub-4 ms fuzz maximum nor a cause for those faults
has been established.

## What changed

| Generation | Scope |
| --- | --- |
| 0 | Fixed whitespace-only block edits, Boolean sequence indices and bounded JSON projection of compound keys. Added regression tests and the fitness recorder. |
| 1 | Separated serialization from stream editing, split parser and resolver routines, and exposed error reason and offset. |
| 2 | Tracked line starts, reduced property allocation and plain-token lookups, and avoided boxing unanchored scalar leaves. |
| 3 | Added opt-in block output, snapshot-scoped path indexes, subtree reads, replacement and key renaming. |
| 4 | Added batch audit and validation, events, JSON conversion, unified diff and per-file atomic quoting. |
| 5 | Split YAML and JSON highlighting. Added file drops, difference details, Markdown and JSON reports, and downloads. |
| 6 | Covered original entries across the corpus, fixed empty keys and tab-separated or omitted block values, guarded short scalar scans and verified packaging across interpreters. |
| Final (UI) | Refactored playground HTML/CSS/JS into a restrained studio-paper monochrome workbench with unified split-pane geometry, clean editorial syntax tokens, modular JS state management, and full frozen + extended re-verification. |

## Gate results

The counts cover the library. C901 is the highest Ruff score across
`src`, `tests`, `scripts` and `web`. The last three columns are milliseconds
from each generation's primary frozen run, including slower runs.
The loader column is a median for 4,000 bytes. Alias and fuzz times are maxima.

| Gen | Revision | Tests | Statements / branches | Comparison inputs | C901 | Loader | Alias | Fuzz |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Start | 0d4c999 | 623 | 1,245 / 514 | — | 10 | 2.741 | 0.5959 | 3.939 |
| 0 | 096a7c6 | 652 | 1,250 / 518 | 66,593 | 10 | 2.825 | 0.8985 | 4.345 |
| 1 | 6580974 | 654 | 1,296 / 512 | 66,593 | 8 | 3.097 | 0.5921 | 6.309 |
| 2 | be0d3df | 662 | 1,370 / 544 | 76,593 | 8 | 1.816 | 0.5011 | 4.345 |
| 3 | ec46e15 | 719 | 1,620 / 624 | 76,593 | 8 | 2.043 | 0.9697 | 5.055 |
| 4 | 10ecf5f | 751 | 1,752 / 678 | 76,593 | 8 | 1.927 | 0.4220 | 3.571 |
| 5 | 142decf | 751 | 1,752 / 678 | 76,593 | 7 | 1.624 | 0.4952 | 4.721 |
| 6 | b99eca0 | 775 | 1,773 / 684 | 86,593 | 7 | 3.247 | 0.9913 | 8.378 |
| Final (UI) | This revision | 775 | 1,773 / 684 | 86,593 | 7 | 1.364 | 0.5864 | 5.241 |

All comparisons above had zero differences in the recorded observations.
The final comparison ran against **both** Gen 5 and the original baseline.
It checked representations, rendered bytes, syntax events, audit results,
resolution options and diagnostics. The baseline check also verified all
16 package exports and 37 public names previously visible in `justyaml.emitter`.
Intentional editor fixes and browser projections have their own assertions.

- The pinned `data-2022-01-17` suite passed all 402 cases. It supplied 308
  valid event streams, 279 JSON references within that set and 94 rejections.
- The 1,161 distinct nonempty real files round-tripped byte for byte. They
  comprised 174 starter workflows, 42 examples, 39 Compose files and 906
  Home Assistant files.
- The final primary run rejected all 10 alias-expansion probes. Its maximum
  was 0.9913 ms against the frozen 5 ms limit. The extended run measured
  1.6578 ms. Both ran 3,000,000 seeded fuzz inputs across eight shards,
  accepted 530,816 and recorded zero unhandled exceptions, crashes or hangs.
  Their maxima were 8.378 and 8.843 ms. Gen 4 measured 3.571 ms.
  The 4 ms fuzz target and the 1 ms alias target were not consistently met.
  In a separate Gen 2 diagnostic the 19-byte input that took 5.855 ms
  took 0.0044 ms on replay. The timing alone does not identify a cause.
  See `investigations/gen2-fuzz-diagnosis.log`.
- `mypy --strict` reported no issues in 14 source files. Ruff 0.17.8 checked
  formatting, lint and C901 at 7. Node.js v24.14.0 checked both JavaScript
  entry points separately. All 15 frozen hashes matched before and after.
  The manifest also matched the copy held outside the repository.

## Edits, conversions and the offline page

| Exercise | Observed result |
| --- | --- |
| Scalar edits | 49,144 individual replacements and 49,144 batched replacements. Four files had no eligible direct scalar. |
| Local additions and removals | 25,490 round trips per style, each restored the starting bytes. Two appends were refused to preserve a final block scalar. |
| Existing entries | 3,344 deletions included 1,268 subtrees. Another 92 deletions were refused to preserve anchors. |
| Rename and replace | 164,614 trials across 1,161 files. 73,708 block and 23,711 scalar replacements, 67,029 renames and 166 protected anchor refusals. |
| Upstream edit cases | 306 loadable streams, 419 collection paths per style, 14 bare pairs promoted to mappings. Of 3,734 further operations, 16 anchor and 97 tag conflicts were refused. |
| Drafts | 1,159 duplicate-key rollbacks and two comment-only inputs checked. Another 10,000 seeded transactions committed and 10,000 rolled back across 120,000 observations. |
| Installed values | Each style passed 114,344 round trips including groups covering 1,112,064 Unicode scalars, 50,000 float64 values, 50,000 strings and 10,000 nested values. |
| Actual limits | Both styles handled an exact 16,777,216-byte example and 100,000 nodes. One-over inputs were refused. Five byte encodings retained the prior snapshot on overflow. |
| Legacy CLI | 1,593 inputs, 1,497 accepted, 96 input errors and 179 findings. All 4,779 status, stdout and stderr comparisons matched across audit, JSON audit and quoting. |

On a 5,000-entry mapping, a profile counted 5,001 scalar conversions for a
cold `get`, one for a repeated lookup and 10,000 for `load` on the same
tree. A committed rename invalidated the old path. A selected alias graph
resolved three source scalars and preserved shared references while leaving
an unrelated broken alias untouched. See `read-scope.log`.

The static playground passed in Chromium at 1440 × 900 and 390 × 844.
The standalone page also passed offline at both sizes, with 19 width checks
from 320 to 1920 pixels, five file codecs through both picker and drag/drop,
mark alignment, clipboard fallback, report limits, downloads, keyboard
navigation, quote preview, apply and undo. An additional offline 1024-pixel
session opened a difference and closed it with Escape. No errors or warnings
appeared in its console.

The embedded Pyodide interpreter (Python 3.12.7) repeated the 402-case suite,
1,161 validated round trips and all nine guide examples, with no external
requests or console errors. Across 1,593 native browser-comparison inputs,
1,576 matched the old projected fields. Sixteen compound-key projections
changed as intended. One `!!omap` input now displays PyYAML's pairs as arrays.
The new detail fields were compared separately from the legacy previews.

## Interpreter matrix

Each environment ran the complete test suite in a separate source copy
with `PYTHONFAULTHANDLER=1`. All ten reported the same test and coverage
counts as the primary run. Each built a fresh virtual environment, installed
the same wheel offline with no dependencies and checked its source bytes,
type marker, nine examples and CLI behavior.

| CPython | Environment identifiers in the evidence |
| --- | --- |
| 3.10.20 | `310` and `310-alt` |
| 3.11.16 | `311` |
| 3.12.10 | `312-alt` |
| 3.12.14 | `312` |
| 3.13.15 | `313` and `313-alt` |
| 3.14.11 | `314` |
| 3.15.3 | `315` and the free-threaded build `315t` |

A separate typed client passed strict mypy checking and executed against
the installed wheel. CPython 3.12.10 and 3.12.14 independently produced
identical wheel and source archive hashes.

## Performance and size

The final comparison used CPython 3.12.14, `PYTHONHASHSEED=0`, the same
logical processor for both trees and fresh processes for each benchmark.
Three paired rounds ran in forward, reverse and forward order. Each table
entry is the median of the three program medians. Negative changes mean
less elapsed time. All eight workflow output digests matched in every
pair. Raw samples are in `output/verification/rsi/paired/gen6-fitness.json`.

| Workload | Original ms | Gen 6 ms | Change |
| --- | ---: | ---: | ---: |
| JustYAML | 2.513 | 1.268 | -49.5% |
| PyYAML SafeLoader | 7.722 | 7.901 | +2.3% |
| ruamel.yaml safe pure | 12.465 | 12.583 | +0.9% |
| cli-audit | 4.630 | 2.711 | -41.4% |
| cli-quote | 8.476 | 5.149 | -39.3% |
| web-compare | 24.715 | 22.083 | -10.6% |
| load | 3.821 | 2.264 | -40.7% |
| flow-sequence | 4.076 | 2.501 | -38.6% |
| quoted-text | 0.280 | 0.165 | -41.1% |
| 100-set | 409.616 | 243.491 | -40.6% |
| 100-set-many | 7.457 | 4.693 | -37.1% |
| load_all | 231.481 | 131.007 | -43.4% |
| iter_load | 233.588 | 132.425 | -43.3% |

The 4,000-byte sample took **1.268 ms**, a 49.5% reduction
from the preserved baseline. This paired median met the 1.90 ms target.
The comparison loaders took 6.23× and 9.92× as long on the same input.
Across 200 loads, raw profiler calls fell from 5,378,602
to 1,687,602 (68.6% fewer).
In a separate adjacent-generation comparison the loader measured
1.734 ms for Gen 5 and
1.283 ms for Gen 6.

With 5,000 documents, `iter_load` used 255,610 traced bytes
against 3,163,146 for `load_all` (8.08%). Both readers
produced the same result digest. The timer excludes allocation tracing.
The input buffer stays resident for both readers.

| Gen | Paired ms | Raw calls / 200 loads | One load, peak B | 5,000 documents, iterator / list peak B | Wheel B | Offline HTML B |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Start | 4.029 | 5,378,602 | 146,779 | 256,195 / 3,163,731 | 24,715 | 18,734,911 |
| 0 | 3.862 | 5,378,602 | 146,779 | 256,195 / 3,163,731 | 24,849 | 18,735,503 |
| 1 | 4.135 | 5,359,602 | 146,739 | 256,107 / 3,163,643 | 26,095 | 18,737,111 |
| 2 | 2.426 | 1,977,602 | 145,987 | 255,602 / 3,163,138 | 27,232 | 18,738,623 |
| 3 | 2.466 | 1,977,602 | 145,987 | 255,602 / 3,163,138 | 31,607 | 18,744,331 |
| 4 | 2.257 | 1,977,602 | 145,987 | 255,602 / 3,163,138 | 33,800 | 18,747,199 |
| 5 | 2.652 | 1,977,602 | 145,987 | 255,602 / 3,163,138 | 33,800 | 18,758,663 |
| 6 | 1.268 | 1,687,602 | 148,619 | 255,610 / 3,163,146 | 34,756 | 18,759,939 |

The curve uses the same corrected profiler for every revision. The first
recorder read `pstats.Stats`, which can merge generated constructors sharing
a filename, line and function name. Its totals differed even for unchanged
code. The revised counter sums `Profile.getstats()` entries before grouping
hotspots. Earlier captures are retained under `original/`. The original
Gen 2 timing pair was 2.785 to
1.705 ms.

These measurements describe a local Windows machine and specific inputs.
Background activity varied during the historical replay. Compare each
revision with its own paired control. The two Gen 6 gate runs overlapped
other verification jobs and measured 3.247 and 3.035 ms. The
CPython 3.12.10 preflight measured 1.749 ms on the same library source.
Seven of eight workflows improved by more than 35% in the final pair.
The remaining workload, `web-compare`, also runs a second parser and
improved by 10.6%, below 20%. In the comparison with Gen 5, `cli-audit`
rose from 3.214 to 3.275 ms while the other seven medians decreased.

Historical comparisons showed substantial variation. For instance, the
Gen 3 flow sequence took 3.350 ms before and 3.214 ms after in the original
run. In the replay it took 4.551 and 6.923 ms respectively. The unmodified
PyYAML comparator also varied in that replay, from 10.045 to 13.809 ms.
The measurements support a faster final tree on the tested workloads.
They cannot establish a speedup at every intermediate step.

## Failed attempts and follow-up

- An early Gen 1 document benchmark reported unexpected trailing content
  at line 19,426 and then exited with Windows status `0xc0000374` during
  garbage collection. Twelve independent replays of the earlier trees
  passed using the default and debug allocators. A later unconstrained
  timing replay hit three `0xc0000005` access violations during document
  loading, profiling and the PyYAML comparator. The six historical pairs
  completed with fixed processor affinity. The evidence does not establish
  the cause. See `investigations/gen1-timing-exception.log`, `investigations/doc-replay.log`
  and `investigations/replay/`.
- The first CLI comparison used `samefile` on an import path inside a ZIP.
  The checker now tests the current module's physical path first. A later
  CLI process exited without a diagnostic. Explicit fault reporting and
  independent reruns completed all 4,779 comparisons.
- The Gen 3 gate rejected lines automatically excluded by type overloads.
  A typed missing-value sentinel restored zero exclusions. No coverage
  settings, test cases or thresholds were relaxed.
- The first standalone clipboard-denial test invoked the mock during
  setup. The corrected test clicks the copy control and verifies the
  selected fallback text. A separate corpus probe identified the `!!omap`
  projection, which is now covered in the offline test.
- The first short-line optimization failed seven existing tests by treating
  a following comment as a key. The shortcut now defers comments to the
  normal scanner. Four indentation regressions and 10,000 generated
  sibling-line comparisons were added. The earlier candidate's failing
  gate remains in `investigations/gen6-candidate.log`.

## Reproduction and integrity

Run from the candidate root with the frozen requirements, Chromium,
Node.js, Ruff and Git Bash or Bash available. Set `prior` to a trusted
extraction of `0d4c999`. The script imports and executes code from that tree.

```sh
export PYTHONUTF8=1 PYTHONHASHSEED=0 PYTHONFAULTHANDLER=1
prior=../gen0-snapshot
sha256sum -c oracle/FROZEN_SHA256.txt && bash oracle/verify_all.sh
bash scripts/verify_extended.sh "$prior"
ruff format --check src tests scripts web
ruff check src tests scripts web
ruff check --select C901 --config lint.mccabe.max-complexity=7 src tests scripts web
node --check web/app.js
node --check web/worker.js
(cd "$prior" && bash oracle/verify_all.sh)
python scripts/rsi_fitness.py --before "$prior" --output output/fitness.json
```

The ZIP places `SHA256SUMS` at its root. Run `sha256sum -c SHA256SUMS` there
before and after rebuilding. The manifest omits itself. The archive has a
separate SHA-256 sidecar. The review package includes the source, both
distributions, static site, single-file page, screenshots, evidence and
two binary-safe patches. `output/JustYAML-incremental.patch` starts at
`0d4c999`. `output/JustYAML-RSI.patch` starts at `3d2657d`. Both apply in
either direction on clean trees. To recover the baseline without Git
history, apply the incremental patch in reverse to **a separate copy** and
check `output/verification/rsi/preexisting.sha256` from its root.

The evidence folder `output/verification/rsi/` includes `extended/` logs,
`gates/` results by generation, `matrix/` interpreter logs, `paired/`
records and `investigations/`. Portable log copies replace local directory
prefixes. All original experiment logs remain in the local lab. Input
archives, interpreters and browser executables are external prerequisites
for rerunning the tests. The offline page itself is self-contained.

The final playground revision passed Chromium static (`oracle/browser.py`) and
offline standalone (`scripts/check_standalone.py`) checks at 1440 × 900 and
390 × 844 across all 19 widths from 320 to 1920 pixels, with five file codecs
through both picker and drag/drop, YAML/JSON highlighting, compound keys,
difference detail dialogs, clipboard fallback, Markdown/JSON reports,
downloads, keyboard navigation, quote preview, apply and undo, with zero
external requests and zero console errors. The Python library, wheel, source
archive and browser package bytes (`justyaml.zip`) remained identical to Gen 6;
the updated offline single-file page measures 18,774,796 bytes.

The final primary gate run after the UI refactor recorded 1.364 ms median
(1.321 ms best) for JustYAML on the 4,000-byte sample against 8.571 ms for
PyYAML SafeLoader and 13.972 ms for ruamel.yaml pure Python, 0.5864 ms worst
Billion Laughs rejection, and 3,000,000 fuzz iterations with zero unhandled
exceptions, crashes or hangs (5.241 ms peak).

```text
d57c9a854e7eeb7ab69e8743fe34f38ec3a8ebfaef131e1effdd34a5997b9118  dist/justyaml-0.1.0-py3-none-any.whl
f86ebab3435820cc1b13d743bb7e183512f31240bf4842ebfa8b010c3e287dc1  dist/justyaml-0.1.0.tar.gz
eb07f1a87a5e24c6238f966eaeedf242529f67921a17f96b938b5b437da30c40  output/JustYAML.html
5aa987f499e349459de9ae9faece0d0419b5a72099022efc6707712982dd4e77  web/dist/justyaml.zip
c8b474352f0c2d2ab3c3c891fb75bd3cf8961b64c4d7e082ac29748a74a0f938  oracle/FROZEN_SHA256.txt
```

The gate covered local builds only. Hosted CI, publishing, uploads, remote
branches and a merge to `main` are outside this verification.
