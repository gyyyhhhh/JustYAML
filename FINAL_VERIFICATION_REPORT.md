# JustYAML 0.1.0 verification

**Local verification passed on December 28, 2026.** The editor can add and
remove entries in block and flow collections. A transaction can commit changes
across several documents or discard all draft edits. The reader can yield one
document at a time. The CLI now has a JSON report, and the playground opens
local files and selects ambiguous words and errors in the source.
[Examples and limits](docs/TRADE_OFFS.md) describe each operation.

The comparison starts from the 54-file working snapshot, including changes
already present on top of `3d2657d`. That snapshot passed 521 tests before
this iteration. The candidate used a separate clean checkout with Git tree
`feb1049705f72d9097dc8c7869fc3a020ae31a64`. Two additional checks
for WASM and value round trips were run against that build and added to the
extended script. The library, playground and installation packages are
unchanged from the measured build. The working branch remains local.
No publication or star count was part of these checks.

## Correctness

| Check | Observed result |
| --- | --- |
| Frozen files | All 15 hashes matched before and after the checks. The manifest matched the independent backup. |
| YAML test suite | 402/402 on `data-2022-01-17`. 308 event streams, 279 applicable JSON references and 94 rejections. |
| Python tests | 623 passed, including the 402 suite cases. Zero skips. All 1,245 statements and 514 branches covered, with no excluded lines. |
| Static checks | Strict mypy passed for 10 library modules. Ruff formatting, lint and C901 checks passed across 32 Python files. Node checked both browser entry points. |
| Alias limits | Ten rejections out of ten attempts. The slowest took 0.7749 ms under a 5 ms ceiling. |
| Fuzzing | 3,000,000 inputs, seed 697761, 8 shards. 530,816 accepted. Zero unhandled exceptions, crashes or hangs. The slowest case took 4.277 ms. |
| Compatibility | 66,593 inputs matched the starting snapshot on syntax, offsets, rendering, events, audit, values, loading options and errors. |
| Configuration corpus | 1,161 distinct nonempty inputs rendered byte for byte. Raw and parsed reads agreed. Quoting affected 175 files and was idempotent. |
| Scalar edits | 49,144 individual changes and 49,144 values changed in batches across 1,157 files. |
| Structural edits | 25,490 add/remove cycles across 1,159 configurations restored the original bytes. Two additional appends correctly left the stream untouched. |
| Generated workflows | 10,000 commits, 10,000 rollbacks and 80,000 comparisons with the Python model, seed 20261229. |
| Installed distribution | Zero runtime dependencies, type marker present, source files matched, six documentation examples and CLI checks passed. |
| Wheel CLI | 1,593 inputs exercised both JSON audit and quoting. 1,497 were valid, 96 produced structured errors and no partial quote output. |
| Typed values | 114,344 round trips through the wheel. Groups of 256 covered all 1,112,064 Unicode scalar values. The other cases used 50,000 binary64 values, 50,000 strings and 10,000 nested values. |

The corpus comes from GitHub Actions starter workflows, Kubernetes examples,
Docker Compose and Home Assistant. The edit checks compare against separately
updated Python values. Individual scalar checks also compare the untouched
prefix and suffix. Two corpus files had no addressable collection and four
had no eligible direct scalar. The official suite describes one fixed data
release. Passing it does not establish conformance on every possible input.

On separate copies of the same configurations, the deletion check sampled
the first, last and a deterministic third path in each eligible document.
It removed 3,344 existing entries, including 1,268 entire subtrees. Another
92 attempts would have removed a referenced anchor. Each was rejected and
left the source unchanged.

A second pass tried structural edits on the 306 upstream streams that load
with the default resolution rules. It checked 419 collection paths. In 14
cases a sequence contained a bare pair, such as `[a: 1]`. Adding a second
key requires braces. Removing the new key leaves `[{a: 1}]`. The check
requires those two braces and exact preservation of every other byte.

### Regression cases from this iteration

- A Kubernetes example ends with a literal block scalar without a final
  line break. Appending a new line can change its string value. The editor
  inserts a mapping key before the final entry when necessary. Two sequence
  appends that would change the value were rejected with the source intact.
- Removing a field from `{ a: 1 , }` must preserve spaces around the
  trailing comma. The deletion now chooses the separator before a final
  entry. The tests also cover compact mappings, indentless lists, mixed
  line endings, non-ASCII text and lookup of a NaN key by identity.
- Deleting an anchor could silently redirect an alias to an older anchor
  with the same value. The editor checks bindings in serialization order
  and refuses the deletion if a surviving alias depends on it.
- A generator feeding a batch can itself edit the stream. Stale offsets
  could then refer to the wrong field. The editor checks the original
  snapshot and refuses to commit the stale batch or transaction.
- The emitter now charges separators, quotes, escapes and each use of a
  repeated value before joining the final string. A list with 255 copies
  of a 65,536-character plain string produced 16,712,191 characters.
  A 256th copy exceeded the limit. The failed transaction left the original
  stream unchanged.
- On a narrow viewport, navigating back from a long line could leave the
  first columns outside the editor. The browser now scrolls back to the
  start whenever the target fits. Output length checks include the last
  projected string.

## Browser and packaging

Chromium ran the static site and the standalone file at 1440×900 and 390×844.
The offline run checked 19 widths from 320 through 1920 pixels at each
height. No external requests or console errors were observed. It exercised
selection by location, keyboard navigation, quoting, undo, input limits,
rejected files, JSON key collisions and oversized output.

On both viewports, downloads matched the expected bytes before quoting,
after quoting and after undo for UTF-8 and both byte orders of UTF-16 and
UTF-32. The examples contained a BOM and mixed line endings. Typing or
pasting resets the download to UTF-8 with LF. The editor accepts local files
up to 256 KiB and displayed text up to 65,536 UTF-16 code units.

The offline WASM check loaded the embedded Pyodide runtime and the exact
same package as the static site, using a test worker entry point. CPython
3.12.7 on Emscripten passed all 402 cases, all 1,161 validated byte round
trips and the six guide examples without external requests.

An additional CPython comparison checked the browser worker's Python
function on the benchmark input and 1,593 pinned inputs. All previous
response fields matched. It verified 279 warning locations and 96 error
positions. The new source metadata changes the full response digest.

All 623 tests, complete coverage and isolated wheel installs passed on
CPython 3.10.20, 3.11.16, 3.12.14, 3.13.15, 3.14.11, 3.15.3 and free-threaded
3.15.3 on Windows. These are single-process library checks. Concurrent edits
to one stream, GitHub-hosted runners, Pages and PyPI publishing were not tested.

## Timings and memory

For 5,000 documents in 247,780 bytes the two readers produced identical
result digests. In a separate pass, `tracemalloc` measured peak Python
allocations of 3,163,731 bytes for `load_all` and 256,195 bytes for
`iter_load`, a 91.9% decrease. Median times over seven runs were 245.440
and 252.380 ms respectively. Both started with the input bytes already
allocated. The iterator keeps this buffer in memory throughout the read.

| Workload | Starting snapshot (ms) | Candidate (ms) | Change in time |
| --- | ---: | ---: | ---: |
| CLI audit | 5.800 | 5.489 | −5.36% |
| CLI quote | 11.049 | 9.460 | −14.38% |
| Browser comparison function | 28.843 | 27.983 | −2.98% |
| Load a 6,590-byte configuration | 4.900 | 4.301 | −12.22% |
| Load 1,000 integers in a flow sequence | 5.607 | 4.594 | −18.07% |
| Load 54,000 characters of quoted text | 0.322 | 0.326 | +1.24% |
| 100 individual edits | 510.204 | 441.749 | −13.42% |
| The same 100 edits in a single batch | 9.567 | 8.186 | −14.44% |

Each cell is the median of three run medians on this host. The run order
was before then after, after then before, before then after. Each edit row
used five groups of one call. The other rows used nine groups of three.
Seven output digests matched exactly. The browser response comparison above
accounts for the extra fields in the remaining workload. Parser invocation counts
were unchanged. The CLI runs in process and the browser function runs in
CPython. These measurements exclude startup, rendering and network activity.
Small differences can reflect run-to-run variation. In the candidate, one
batch parsed twice and took 8.186 ms compared with 101 parses and 441.749 ms
for individual edits. Both produced the same bytes.

An earlier attempt at this paired benchmark stopped before the first
candidate timing. Windows reported an access violation during the initial
comparison. The active Python frame was in the PyYAML scanner. The cause
remains unknown. The table uses a fresh, complete set of three pairs.
Repeating the same CLI and comparison checks in 40 new processes, half
with the debug allocator, produced the expected digest on all 200 runs.
See `timing-exception.log` and `comparison-stress.log` in the verification
directory. This event occurred outside the fuzzing run.

The separate frozen benchmark on a 4,000-byte service configuration measured
2.856 ms for JustYAML, 8.554 ms for PyYAML SafeLoader and 14.067 ms for
ruamel.yaml in pure Python mode. These numbers describe this sample and
machine only.

## Reproduce

The main gate used Windows, CPython 3.12.14, Node.js v24.14.0 and Git Bash.
It reused the digest-checked input archives and a local Chromium installation.
On this machine `PLAYWRIGHT_NODEJS_PATH` selected the system Node executable
and `PLAYWRIGHT_BROWSERS_PATH` selected the browser cache.

```bash
python -m pip install -r oracle/requirements.txt
python -m playwright install chromium --only-shell
bash scripts/verify_extended.sh
```

The script starts with the frozen gate. It saves the output of each stage
under a new `output/verification-*` directory. The bundle includes the
recorded logs in `output/verification/` and file hashes in `SHA256SUMS`.
Review screenshots are archived in `output/verification/screenshots/`.
A rerun writes fresh screenshots to `output/playwright/`. An earlier
recheck changed eight antialiased pixels at the edge of a button, so
regenerated screenshots are kept separate from the archived evidence.
Use `sha256sum -c SHA256SUMS` in the extracted bundle to verify all files.

For the optional historical comparison, use a separate, trusted copy of the
starting snapshot. The bundle includes `output/JustYAML-incremental.patch`.
Applying it in reverse in a **separate copy** restores the 54 earlier source
files. From the root of that copy in Bash, keep line endings unchanged for
the byte comparison. The Git override applies only to this command.

```bash
git -c core.autocrlf=false apply --reverse output/JustYAML-incremental.patch
sha256sum -c output/verification/preexisting.sha256
```

Then supply its path as the argument to `bash scripts/verify_extended.sh`.
Run the same workflow benchmark in each checkout with the same interpreter
and `PYTHONHASHSEED=0`.

### SHA-256 of verified files

```text
c8b474352f0c2d2ab3c3c891fb75bd3cf8961b64c4d7e082ac29748a74a0f938  oracle/FROZEN_SHA256.txt
99f45e8a30366961f17dc295335a2704167b4e2966a61b9581a91de3bbb8729a  dist/justyaml-0.1.0-py3-none-any.whl
a1c96dc6e82ca145108b257e420a24c09c0a6ac29def310d875d988aba4751f6  dist/justyaml-0.1.0.tar.gz
24df915c66e14b445c0642bd58b08564d238c28866d470e5af8aa45b31183e07  output/JustYAML.html
6fb0bb02b7fb4320143817226b537be11bacb5b3db8a0d2e65bc8767e8fbec4b  web/dist/justyaml.zip
```
