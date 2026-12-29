# Using JustYAML

Use `load` for Python values and `parse` to change an existing configuration. The
library runs on Python 3.10 or later with the standard library. From a checkout
with a built wheel, install it with the following command.

```sh
python -m pip install --no-deps dist/justyaml-0.1.0-py3-none-any.whl
```

## Audit a workflow for YAML 1.1 compatibility

An unquoted `on` key can become the boolean `true` when an older loader reads
a GitHub Actions workflow. The first command reports ambiguous keys and
values with one-based line and column numbers. The second writes a quoted
copy to standard output. All three commands accept a path or read standard input
when the path is omitted.

```sh
python -m justyaml workflow.yml
python -m justyaml --quote workflow.yml > quoted.yml
python -m justyaml --json workflow.yml
```

Use a different output path. Shell redirection can truncate a file before
the program reads it. The command reads and writes bytes. For byte-exact
edits in a shell that converts redirected output to text, use the Python API.
The audit exits with 1 for findings and 0 for a clean stream. Successful
quoting exits with 0. All three modes validate the stream with the default loader
and exit with 2 for input errors.

Use the third command in CI. It prints one JSON object to stdout with
`file`, `findings` and `error`. Each finding includes `line`, `column`,
`value` and `legacy_boolean`. A clean report has an empty list and a null
error. An input failure returns an empty list plus an error containing
`type`, `message` and, for YAML errors, one-based `line` and `column`.
JSON and text audits have the same exit codes. `--json` and `--quote` are
mutually exclusive.

### Check all five migration hazards

Use `--compat` for the broader audit. The original `audit()` and default CLI
still report only legacy boolean words. `audit_compat()` walks unquoted,
untagged scalar tokens in source order. It returns a list of immutable
`CompatWarning` objects with `kind`, `value`, `line`, `column` and `detail`.
Locations are one-based. Aliases do not repeat findings at the reference.

| Kind | Example | What may change in a YAML 1.1 consumer |
| --- | --- | --- |
| `legacy_boolean` | `on`, `NO`, `y` | A string becomes a boolean. The single-letter forms depend on the loader. |
| `legacy_octal` | `0644` | A decimal value of 644 becomes octal 644, or decimal 420. |
| `sexagesimal` | `1:30` | Text becomes a base-60 number, here 90. |
| `implicit_timestamp` | `2026-01-01` | Text becomes a date or timestamp. |
| `merge_key` | `<<` in key position | A literal key can trigger a mapping merge. |

```python
import justyaml as yaml

text = "on: push\nmode: 0644\ndate: 2026-01-01\n"
warnings = yaml.audit_compat(text, checks={"legacy_octal", "implicit_timestamp"})
assert [(w.kind, w.value, w.line, w.column) for w in warnings] == [
    ("legacy_octal", "0644", 2, 7),
    ("implicit_timestamp", "2026-01-01", 3, 7),
]
assert [w.value for w in yaml.audit(text)] == ["on"]
```

Omit `checks` to enable every rule. An empty iterable selects none and an
unknown name raises `ValueError`. The rules recognize source spellings.
They do not validate calendar dates or predict every loader's constructors.
The Python audit only needs syntax. The CLI validates Core values first,
so a dangling alias or duplicate key returns status 2.

```sh
python -m justyaml --compat .github/workflows manifests
python -m justyaml --compat --json .
python -m justyaml --format --indent 4 --multiline block --sort-keys config.json
```

### Validate, preview and convert

```sh
python -m justyaml --validate --json workflow.yml compose.yaml
python -m justyaml --quote --diff workflow.yml compose.yaml
python -m justyaml --quote --in-place workflow.yml compose.yaml
python -m justyaml --events workflow.yml
python -m justyaml --to-json compose.yaml
```

Both audits, validation, diff and in-place quoting accept multiple files
and directories. Directory scans include regular `.yaml` and `.yml` files
recursively, with case-insensitive extensions and lexical path order within
each argument. Scans include `.github/workflows` and skip nested `.git`
directories, symlinks and Windows junctions. An explicitly named file can
use any extension. An empty directory has zero findings.

With no path the command reads standard input. A single `-` can stand
for stdin in a batch. In-place quoting requires file paths for every input.
Events, formatting, JSON conversion and quoted YAML on stdout each take one
file or standard input. They reject directory arguments.

| Command | Output | Exit status |
| --- | --- | --- |
| Audit, optionally `--json` | Ambiguous words and locations | 1 with findings, 0 when clean |
| `--compat`, optionally `--json` | Five kinds of YAML 1.1 migration findings | 1 with findings, 0 when clean |
| `--validate`, optionally `--json` | Silent success or a report with `file`, `valid` and `error` | 0 for a valid stream |
| `--quote --diff` | UTF-8 unified diff of LF-normalized text, with the initial BOM removed | 1 if a change is pending, otherwise 0 |
| `--quote -i` or `--quote --in-place` | Writes changed files only | 0 on success |
| `--events` | Syntax events, even for streams with duplicate keys or unresolved aliases | 0 if the syntax parses |
| `--to-json` | One UTF-8 JSON value, or an array for zero or multiple documents | 0 on success |
| `--format` | UTF-8 block YAML with LF line endings and `---` between documents | 0 on success |

Errors return 2. A batch processes paths in order and returns the highest
status. With more than one input, `--json` wraps the per-file reports in
`{"files": [...], "exit_code": ...}`. A single input retains the original
object shape. Validation applies the default Core loader checks, including
aliases, duplicate keys and expansion limits. It cannot validate the schema
of an application such as Kubernetes.

Use the diff to review a change before writing it. In-place quoting writes
a temporary file in the same directory, flushes and syncs its bytes, checks
the original bytes again, copies the mode bits and calls `os.replace`.
Changed targets must be regular files. Each replacement is atomic for that
path. Earlier successes stand if a later input fails. There is no backup or
exclusive lock, so arrange single-writer access. Replacing a directory entry
can break hard-link sharing and change ownership or other file metadata.

`--to-json` keeps floats, converts non-string scalar keys to their JSON
spelling and rejects non-finite numbers, compound keys, and collisions such
as `1` and `"1"` in the same mapping. The command buffers the complete result
and permits up to 16 MiB of UTF-8 including the final LF. A downstream
consumer may still round long integers.

`--format` resolves values with `preserve_floats=True` and serializes them
again. It drops comments, presentation choices and anchors. Empty or
comment-only input produces no documents. Use `--indent N` for a positive
mapping indentation step, `--sort-keys` to sort recursively and
`--multiline block` (or bare `--multiline`) for literal text. The default is
`--multiline quoted`. The command checks the entire output against a 16 MiB
UTF-8 limit before writing, including document separators. If a later
document fails, stdout stays empty.

```python
import justyaml as yaml

original = b"on: [push, pull_request]  # triggers\r\nenv: {COUNTRY: NO}\r\n"
stream = yaml.parse(original)
assert stream.quote_legacy_booleans() == 2
assert stream.render() == b'"on": [push, pull_request]  # triggers\r\nenv: {COUNTRY: "NO"}\r\n'
assert yaml.load(stream.render()) == yaml.load(original)
assert stream.quote_legacy_booleans() == 0
```

This edit wraps the plain words reported by `audit` in double quotes across
all documents. It leaves quoted strings, explicit tags, comments and block
scalar text alone. An anchor is edited at its definition. All changes are
validated together before they take effect. A stream with no matching words
returns zero without further validation. This covers the legacy boolean
spellings, including single-letter forms. It does not convert numbers, dates
or merge keys. Review the edits if an older consumer expects booleans.

## Edit a configuration

```python
import justyaml as yaml

source = b"country: NO\r\nserver:\r\n  port: 80  # public\r\n"
assert yaml.load(source)["country"] == "NO"
assert yaml.audit(source)[0].legacy_boolean is False

tree = yaml.parse(source)
tree.set(("server", "port"), 443)
assert tree.render() == source.replace(b"80", b"443")
assert yaml.load(tree.render())["server"]["port"] == 443
```

For files, use `Path.read_bytes()` and `Path.write_bytes()` to avoid automatic
newline translation. Byte inputs retain their UTF-8, UTF-16 or UTF-32 encoding,
byte order and byte order mark. For UTF-16 and UTF-32 without a mark, start
with an ASCII character so the leading byte pattern identifies the encoding.
String inputs return strings. Node offsets refer to decoded text with line
breaks normalized to LF.

The editor splices replacements into the original source. It reparses the
stream and resolves the edited document before committing a change. A failed
edit leaves the stream unchanged. Old node references remain snapshots.

- A path contains scalar mapping keys and integer sequence indices. Use
  `document=1` for the second document and an empty path for a scalar root.
- `set` and `set_many` replace existing direct scalar values. Use `add` and
  `remove` for collection entries. Change an anchor at its definition to
  affect its aliases. Paths cannot pass through aliases or compound keys.
- A changed block scalar becomes a quoted string when the replacement is text.
  Its header comment and the surrounding line endings survive. Untouched
  nodes are never reserialized.
- A sequence index must be an integer. Booleans raise `TypeError` even
  though Python treats them as integers in many other contexts.
- Lookup distinguishes `1`, `True` and `1.0` and accepts any floating NaN
  for a `.nan` key. The loader still rejects keys that collide in a Python
  dictionary. For new values use lists and dictionaries. Passing tuples or
  frozensets as values to `add`, `replace` or `append_document` raises `TypeError`.

### Inspect a path without loading every value

```python
import justyaml as yaml

tree = yaml.parse("base: &b [80, 443]\nports: *b\noptional:\n---\nid: 7\n")
assert tree.node(("ports",)).kind == "alias"
assert tree.get(("ports",)) == [80, 443]
assert tree.get(("base", -1)) == 443
assert tree.exists(("optional",)) and tree.get(("optional",), "fallback") is None
assert tree.get(("absent",), "fallback") == "fallback"
assert tree.get(("id",), document=1) == 7
assert not tree.exists(("ports", 0))
```

`node` returns a frozen syntax node. `exists` tests for a direct path and
distinguishes a missing entry from an explicit or omitted null. `get` returns
a fresh resolved value. Omitting the fallback propagates `KeyError` or
`IndexError` for a missing path or document. Giving a fallback only handles
these lookup errors. Invalid tags or unresolved aliases in the selected
value still raise errors.

`get(path, preserve_floats=True)` keeps whole decimal values as floats, including
ones reached through an alias. The default follows `load`. Paths use the
default Core key types in either case.

Each visited mapping gets a scalar key index for that snapshot. A selected
alias resolves the preceding anchor with that name in its own document.
Paths stop at aliases, so use the definition's path to address a descendant.
The resolver follows only the selected subtree and its dependencies. These
reads do not certify unrelated values. Use `validate=True` to check the
entire stream. For duplicate keys in unvalidated syntax the direct index
selects the first occurrence.

### Make several changes together

Use `set_many` with an iterable of `(path, value)` pairs for one document.
Paths refer to the same starting text and may arrive in any order. A nonempty
batch reparses the result once. If two paths select the same scalar, even
through positive and negative sequence indices, the whole batch fails with
`YAMLError`. Missing keys and invalid indices raise `KeyError` and `IndexError`.
An empty batch leaves the stream untouched.

```python
import justyaml as yaml

tree = yaml.parse(b"host: 'localhost'\r\nports: [80, 443] # public\r\n", validate=True)
tree.set_many([(("ports", 0), 8080), (("host",), "example.org")])
assert tree.render() == b"host: 'example.org'\r\nports: [8080, 443] # public\r\n"
assert yaml.load(tree) == {"host": "example.org", "ports": [8080, 443]}
```

### Add and remove entries

```python
import justyaml as yaml

source = b"server:\r\n  ports: [80, 443]  # public\r\n  debug: true\r\n"
tree = yaml.parse(source, validate=True)
tree.add(("server", "ports", 1), 8080)
tree.add(("server", "limits"), {"retries": 3})
tree.remove(("server", "debug"))
assert tree.render() == (
    b"server:\r\n  ports: [80, 8080, 443]  # public\r\n  limits: {retries: 3}\r\n"
)
```

The last path component names a new scalar mapping key or a sequence
position. Insert before index zero to prepend. Use the sequence length to
append. A duplicate key raises `DuplicateKeyError`. Removal accepts negative
indices. Removing the last entry leaves `[]` or `{}`. Both methods accept
`document=` and require a nonempty path.

Each operation changes separators and indentation locally. New collections
use flow style by default. Pass `style="block"` for an indented subtree in a
block collection. Within flow syntax new collections stay in flow style.
A bare pair in a sequence such as `[a: 1]` needs
braces when a second key is added. Removing that key leaves `[{a: 1}]`.
Removing a block entry also removes comments
inside its span. Standalone comments outside the span stay where they are.
The editor does not infer which entry a free-standing comment describes.
It checks the candidate against a separately updated Python value before
committing. Removing an anchor still referenced outside the deleted entry
fails, even when an older anchor with the same name has an equal value.

If the last value is a block scalar without a final line break, adding a
mapping key can place it **before** the last entry. Appending to a sequence
raises `YAMLError` if adding a line break would change that scalar. The
original bytes remain intact. Inserting at another position is still possible.

For `add` and `replace` in block style, the default `indent=None` infers
the indentation step from the surrounding block or a sibling. With no
usable example it falls back to two spaces. Set a positive integer to
override it for the new subtree.

```python
import justyaml as yaml

tree = yaml.parse("server:\n    port: 443\n    timeout: 4.0\n")
tree.add(("server", "tls"), {"cert": "a.pem"}, style="block")
assert tree.render().endswith("    tls:\n        cert: a.pem\n")
assert type(tree.get(("server", "timeout"), preserve_floats=True)) is float
tree.replace(("server", "tls"), {"cert": "b.pem"}, style="block", indent=2)
assert tree.render().endswith("    tls:\n      cert: b.pem\n")
```

### Rename a key or replace a subtree

```python
import justyaml as yaml

raw = b"server:\r\n  bind: 'localhost'  # endpoint\r\n  mode: off  # keep\r\nend: true\n"
tree = yaml.parse(raw, validate=True)
with tree.transaction() as draft:
    draft.rename(("server", "bind"), "host")
    draft.replace(("server", "mode"), {"ports": [80, 443]}, style="block")
    draft.add(("server", "labels"), ["NO", "edge"], style="block")
assert tree.render() == (
    b"server:\r\n  host: 'localhost'  # endpoint\r\n  mode:  # keep\r\n"
    b"    ports:\r\n      - 80\r\n      - 443\r\n"
    b'  labels:\r\n    - "NO"\r\n    - edge\r\nend: true\n'
)
assert tree.get(("server", "mode", "ports", 1)) == 443
```

`rename` changes one scalar mapping key in place. Its position and value
subtree survive. A duplicate target raises `DuplicateKeyError`. `replace`
accepts a direct scalar, alias or collection, including the root at `()`.
Replacing an alias detaches that occurrence. Replacing its definition keeps
the anchor and updates its references. Both methods protect referenced
anchors that would disappear. An incompatible explicit tag can prevent a
change. Comments inside a replaced subtree belong to that subtree. Outside
text, including independent comments, retains its original bytes.

### Append or remove a document

```python
import justyaml as yaml

tree = yaml.parse(b"\xef\xbb\xbf# deployment\r\n")
tree.append_document({"name": "api"})
first = tree.render()
tree.append_document({"name": "worker"}, style="flow")
assert tree.render() == first + b"---\r\n{name: worker}\r\n"
tree.remove_document()  # The default index is -1.
assert tree.render() == first
tree.remove_document(0)
assert tree.render() == b"\xef\xbb\xbf# deployment\r\n"
```

Use `append_document(value, style="block", indent=2)` to start an empty
or comment-only stream. Direct value edits on a stream with no documents
raise `YAMLError`. `remove_document(document=-1)` accepts positive and
negative indices. An out-of-range index on a nonempty stream raises
`IndexError`. Both document operations reparse and resolve the whole result
and check the other documents before committing.

Document removal keeps adjacent standalone comments, and removes the
selected document's directives and content. It can retain or insert `...`
to protect the preceding block scalar or a following implicit document.
An ASCII start marker can keep a BOM-less UTF-16 or UTF-32 stream
recognizable when its new first token starts with a non-ASCII character.
Appending to an unterminated line adds a line break. If that would change
a block scalar, the operation raises `YAMLError` and preserves the input.

### Commit several operations together

Use `transaction()` when later edits depend on earlier changes. Work on the
draft inside the block. A normal exit publishes the draft to the original
stream. If an exception leaves the block, all draft changes are discarded.

```python
import justyaml as yaml

tree = yaml.parse("steps: [old, build]\n---\nretries: 1\n", validate=True)
with tree.transaction() as draft:
    draft.remove(("steps", 0))
    draft.add(("steps", 1), "test")
    draft.set(("retries",), 3, document=1)
    assert tree.render().startswith("steps: [old, build]")
assert tree.render() == "steps: [build, test]\n---\nretries: 3\n"
```

The draft shares immutable nodes until the first edit. Each operation still
reparses and performs its normal checks. Use `set_many` within a draft to
group independent scalar replacements. Changing the parent while a draft
is open raises `YAMLError` on commit and keeps the newer parent. An exception
caught inside the block allows earlier successful edits to commit. No file
is written automatically. Synchronize access yourself across threads.

## Choose a representation

| Entry point | Result | Behavior |
| --- | --- | --- |
| `events(data)` | Iterator of event lines | Exposes tags, styles, anchors and aliases before resolution. Each document is parsed before its events are emitted. |
| `parse(data)` | Editable stream | Checks syntax. An unknown alias or duplicate key can survive until resolution. |
| `load(data)` | A Python value | Accepts at most one document. Empty input returns `None`. |
| `iter_load(data)` | Iterator of values | Resolves each document on demand. Later errors surface as iteration proceeds. |
| `load_all(data)` | List of values | Resets anchors at each document. The expansion budget spans the stream. |
| `audit(data)` | List of warnings | Flags unquoted legacy boolean words, including keys. Coordinates start at one. |
| `audit_compat(data, checks=None)` | List of `CompatWarning` | Finds selected YAML 1.1 scalar spellings and merge keys. |

Pass an existing `Stream` to `events`, `audit`, `audit_compat`, `load`, `iter_load` or `load_all`
to reuse its syntax. Iterators use the snapshot present when iteration starts.
Each load builds fresh Python values with its own options and resource budget.
Changing a returned list or dictionary cannot edit the source. For a single
read, passing text or bytes directly lets the parser process documents in order.

```python
import justyaml as yaml

data = b"---\njob: build\n---\njob: test\n"
assert [doc["job"] for doc in yaml.iter_load(data)] == ["build", "test"]
```

With raw input, `iter_load` avoids retaining all previous results. The input
buffer is still held in memory, and character validation examines the whole
buffer. It is not a chunked file reader. Consume the entire iterator to check
all documents. The node budget spans the stream, as with `load_all`.

By default `parse` checks syntax alone. Use `parse(data, validate=True)` to
check each document with the default loader rules before parsing the next.
This is useful before editing a file that must already be valid. To inspect a
stream with nondefault loading options, call `parse(data)` followed by
`load_all(tree, ...)`.

The resolver follows YAML 1.2 Core with some Python representation choices.
Unquoted `yes`, `on` and `NO` remain strings. Timestamps stay text. The legacy
merge key `<<` stays a literal key. Unknown tags never invoke constructors.
Use PyYAML's SafeLoader when an existing application requires its legacy scalar
and merge behavior.

Plain whole decimals such as `4.00` become integers by default within the
exact integer range used by the resolver. Pass `preserve_floats=True` for
float values. An explicit `!!float` also preserves the float type. Sequence
keys become tuples and mapping keys become frozen sets of pairs. Python
dictionary equality can make keys such as `true` and `1` collide. Duplicate
keys raise `DuplicateKeyError` unless `strict_duplicate_keys=False` selects
last-value-wins behavior.

## Serialize a new document

```python
import justyaml as yaml

value = {"job": {"steps": ["test", "on"], "env": {}}, "name": "42"}
assert yaml.dump(value) == '{job: {steps: [test, "on"], env: {}}, name: "42"}\n'
text = yaml.dump(value, style="block", indent=2, sort_keys=True)
assert text == 'job:\n  env: {}\n  steps:\n    - test\n    - "on"\nname: "42"\n'
assert yaml.load(text) == value
```

`dump` returns text with a final LF. Flow style is the default. Block style
uses a positive integer `indent` for values nested below mapping keys.
Compact sequences have a dash and a space before each item. Empty
collections use `[]` and `{}`. Multiline strings use double-quoted escapes by default.
Legacy boolean words and numeric-looking strings are quoted. Tuple and
frozen mapping keys can be emitted as explicit keys. The default preserves
mapping order. `sort_keys=True` sorts recursively, grouping mixed keys by
Python type name. New serialization expands repeated references and does
not carry source anchors or comments.

```python
import justyaml as yaml

steps = {"run": "echo ready\necho done", "note": "  keep this indent\n"}
text = yaml.dump(steps, style="block", multiline="block")
assert text == "run: |-\n  echo ready\n  echo done\nnote: |2\n    keep this indent\n"
assert yaml.load(text) == steps
```

Set `multiline="block"` with `style="block"` to write printable multiline
strings as literal scalars. `|-` strips the final break, `|` keeps one, and
`|+` preserves additional or blank-only lines. A leading space or blank
line may require an explicit indentation digit such as `|2`. YAML permits
one digit, so that step is capped at nine for these literals. Flow style,
mapping keys and text that needs control-character escapes keep their
quoted spelling. CR, tab and nonprintable characters use escapes.

## Resource limits

The scanner accepts up to 16 MiB of bytes or 16,777,216 string characters,
with a nesting limit of 100 and a syntax budget of 200,000 parser entries.
Integer input tokens are limited to 640 characters. Resolution defaults to
`max_nodes=100_000` and `max_alias_depth=32`. Aliases share their target
objects in memory and consume the target's logical weight each time they
appear. Recursive references are rejected. Catch `LimitError` for resource
limits or `YAMLError` for all library input errors. The depth limit of 100 also
applies to the expanded collection graph, including compound mapping keys.

`dump` allows up to 100,000 nodes. Flow output keeps the existing limit of
16,777,216 characters. Block output counts up to 16 MiB in UTF-8. Both
include punctuation, escaped text, indentation and the final LF. Repeated
references are charged for each occurrence and cycles fail the depth check.
A batch of replacements that would exceed the input size limit fails without
changing the stream.

The parser holds source text and document trees in memory. For large batch
jobs, measure a compiled loader against representative inputs and check the
schema differences before switching. The benchmark in `oracle/bench.py`
compares only pure-Python paths on a single generated configuration.

## Browser comparison

Run `python scripts/build_web.py` from the repository. The first build downloads
the pinned browser assets and checks their digests. Open `output/JustYAML.html`
directly for offline use, or serve `web/dist/` over HTTP. The Python wheel has
no browser dependencies.

The playground runs both parsers in a worker. It displays JSON projections,
converting keys to strings, dates and non-finite values to text, and multiple
documents to a list. It reports key collisions during JSON conversion. The
event view shows JustYAML syntax before those conversions. Differences are
computed in Python so JavaScript cannot round long integer identifiers.
The **Types** example compares dates, timestamps and binary data. The table
and detail view retain `date`, `datetime` and `bytes` labels even when the
projected strings match. Binary data uses Base64. A path ending in `(key)`
identifies a difference in the mapping key itself.

Select **Workflow** and **Preview quotes** to see the proposed line changes.
**Apply quotes** updates the input and runs both parsers again. **Undo quotes**
restores the original input until you edit it or change examples. The quote
count refers to source words. One word can affect multiple paths through
aliases, or produce no difference between the two displayed loaders.
Click a word under the input to select its source text. Use the arrows,
`F8` or `Shift+F8` to move between findings. **Go to error** locates the
JustYAML error in the source. Rerun after a manual edit to refresh locations.

Choose **Open file** or drop a single `.yaml` or `.yml` file into the editor.
Files can be up to 256 KiB. The input field displays
LF line endings. Until you type or paste, downloads preserve the underlying
encoding, BOM and mixed line endings, including after applying or undoing
quotes. Manual edits and examples download as UTF-8 with LF line endings.

The input field accepts 65,536 UTF-16 code units. The worker has a four-second
comparison timeout and a separate startup timeout. The table shows up to 100
differences. Choose a path for a detailed view. The **Markdown** and **JSON**
buttons copy the displayed rows with the total count and the value types.
Each side includes up to 4,096 characters of JSON spelling. A flag identifies
shortened values. If the browser denies clipboard access the report opens
with its text selected for manual copying.

Use `Tab` to insert two spaces or indent a selection and `Shift+Tab` to
unindent. `Enter` carries leading spaces forward. `Esc` followed by `Tab`
or `Shift+Tab` moves focus out of the editor. The header button cycles
through system, dark and light themes. The browser stores only the theme
preference in local storage, when available.

**Share** compresses the editor text with raw DEFLATE and copies a Base64URL
fragment beginning with `#s=`. The hosted build includes the site URL. The
offline build copies just the fragment so it does not expose a local file
path. Append the fragment to the URL of another copy of `JustYAML.html`
to restore the text and run both parsers. Shared text uses LF, regardless
of the input file's encoding. Links are limited to 8,192 characters, and
decompression stops at the editor limit. A browser without the required
compression support can still download the source.

Anyone with the URL can read its contents. Do not share secrets. The
fragment can remain in browser history or on the clipboard. Sharing
requires no network request.

Run again with `Ctrl+Enter` or `Cmd+Enter` after an edit. The download icons
save the current JustYAML JSON projection and event stream as UTF-8. The
browser can display a compound key as JSON text and a non-finite float as
a string. For strict conversion use `--to-json`. Syntax coloring is a visual
aid. The Python parser in the worker handles validation. Download the input
before reloading to keep your edits.

## Verify actual changes

From a clean checkout with the dependencies in `oracle/requirements.txt` and
Chromium installed, run `bash scripts/verify_extended.sh`. It runs the frozen
gate first, then the offline browser, installed wheel, CLI, edit checks and
benchmarks. Each invocation keeps its logs in a separate folder under
`output`. An optional argument names a trusted previous checkout for the
differential test and byte comparisons of the three original CLI modes.

`python -I -S scripts/check_cli.py` imports the built wheel directly with
site packages disabled. It checks JSON reports, exit status, the absence
of partial output on errors and the bytes produced by `--quote` against
the pinned inputs.

`python -I -S scripts/check_wave2.py` checks the wheel's compatibility
audit, literal scalar round trips, document edits and recursive CLI scans.
It also reloads the formatted output of every accepted fixture under
three formatting configurations and compares types as well as values.

After the fixture step, run `python scripts/check_edits.py` to compare raw and
parsed reads and check quoting, one individual edit per eligible file and
one batch of all eligible values per document. Batch changes use distinct
strings in reverse source order and are compared with a separately updated
Python object. Add
`--all-values` to replace every direct, untagged, unanchored scalar value on
its own copy. The check compares the untouched prefix and suffix as bytes,
then reloads the result and compares the full stream against an independently
updated Python object. A configuration with only comments or empty collections
can be checked for quoting and unchanged rendering without a direct value edit.

`python scripts/check_structures.py --all` inserts and removes an entry in
each reachable collection of the pinned configurations. It compares resolved
values with an independent Python model and checks byte restoration after
removal. It also samples existing entries for deletion, checks anchor
protection and verifies that appending cannot change a final block scalar.
For the loadable upstream syntax examples it checks the exact braces added
when a bare pair becomes a mapping.

`python scripts/check_replacements.py --all` tries cross-type replacements
and key renames at existing paths in the upstream examples and the real
configuration corpus. It checks candidate values, key order and alias
bindings against a model built from the original data. Refused changes
must leave both the bytes and the snapshot intact.

`python scripts/check_mutations.py` exercises sequences of operations across
encodings. Each case checks a failed transaction, a successful transaction,
the intermediate values and the committed state. On failure it prints a
seed for replay.

Run `python scripts/bench_documents.py` to compare the elapsed time and
traced peak Python allocations of `load_all` and `iter_load`. It feeds both
readers the same bytes and checks a digest of all results. Timed runs and
memory measurements are separate.

For a refactor, run `python scripts/check_equivalence.py ../prior-checkout`
from the new checkout. Supply a trusted local copy of the previous JustYAML
source. The script imports that package and compares the two versions on
pinned inputs and deterministic generated cases. It stops at the first
discrepancy and prints the input for a regression test.

Run `python scripts/bench_workflows.py` from the checkout to time the CLI,
browser comparison function, loader and editor. For a baseline, run the
same script by absolute path with the previous checkout as the working
directory. Use the same Python version, dependencies and `PYTHONHASHSEED`.
Check matching output digests and parser counts before comparing times.
Timings exclude process startup, browser rendering and network activity.

For paired measurements, run the frozen gate in each trusted checkout first.
From the candidate checkout with Ruff on the search path, run the following
command.

```sh
python scripts/rsi_fitness.py --before ../prior-checkout --output output/fitness.json
```

The script collects coverage, test counts, C901 scores, call counts, traced peaks
and artifact sizes. It times three pairs in forward, reverse and forward
order with a fixed hash seed, retains the raw samples and compares workflow
digests. It executes Python code from both trees. Use only trusted checkouts.
The block and flow serialization measurements use the value produced by
loading the same 4,000-byte service list. Each measurement times nine
batches of 15 calls. Parsing and round-trip checks run outside the timer.

Run `python scripts/bench_editor.py` after building the offline page to
measure the editor separately. Chromium inserts one character per frame
for 36 frames at the end of each of six buffers. The script reports the
median, 95th percentile and maximum intervals in milliseconds. It counts
an interval over 1.5 times the local idle median as slow. These measurements
depend on the display and scheduler. The script also checks the inserted
text, highlighting, update count and reuse of line numbers.
