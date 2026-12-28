# Using JustYAML

Use `load` for Python values and `parse` to change an existing configuration. The
library runs on Python 3.10 or later with the standard library. From a checkout
with a built wheel, install it with the following command.

```sh
python -m pip install --no-deps dist/justyaml-0.1.0-py3-none-any.whl
```

## Check a workflow for YAML 1.1 boolean words

An unquoted `on` key can become the boolean `true` when an older loader reads
a GitHub Actions workflow. The first command reports ambiguous keys and
values with one-based line and column numbers. The second writes a quoted
copy to standard output. Both commands accept a path or read standard input
when the path is omitted.

```sh
python -m justyaml workflow.yml
python -m justyaml --quote workflow.yml > quoted.yml
```

Use a different output path. Shell redirection can truncate a file before
the program reads it. The command reads and writes bytes. For byte-exact
edits in a shell that converts redirected output to text, use the Python API.
The audit exits with 1 for findings and 0 for a clean stream. Successful
quoting exits with 0. Both modes validate the stream with the default loader
and exit with 2 for input errors.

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

The editor retains the source and splices in a replacement. It reparses the
stream and resolves the edited document before committing the change. A failed
edit leaves the stream unchanged. Calling `set` repeatedly costs a full parse
per call. Old node references remain snapshots.

- A path contains scalar mapping keys and integer sequence indices. Use
  `document=1` for the second document and an empty path for a scalar root.
- Only existing direct scalar values can be replaced. Change an anchor at its
  definition to affect its aliases. Collection insertion, removal and edits
  through an alias are outside this API.
- A changed block scalar becomes a quoted string when the replacement is text.
  Its header comment and the surrounding line endings survive. Untouched
  nodes are never reserialized.
- `dump` writes new flow-style YAML for scalars, sequences and dictionaries.
  Use an editor such as ruamel.yaml for structural changes that need to carry
  comments between nodes.

## Choose a representation

| Entry point | Result | Behavior |
| --- | --- | --- |
| `events(data)` | Iterator of event lines | Exposes tags, styles, anchors and aliases before resolution. Each document is parsed before its events are emitted. |
| `parse(data)` | Editable stream | Checks syntax. An unknown alias or duplicate key can survive until resolution. |
| `load(data)` | A Python value | Accepts at most one document. Empty input returns `None`. |
| `load_all(data)` | List of values | Resets anchors at each document. The expansion budget spans the stream. |
| `audit(data)` | List of warnings | Flags unquoted legacy boolean words, including keys. Coordinates start at one. |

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

## Resource limits

The scanner accepts up to 16 MiB of bytes or 16,777,216 string characters,
with a nesting limit of 100 and a syntax budget of 200,000 parser entries.
Integer input tokens are limited to 640 characters. Resolution defaults to
`max_nodes=100_000` and `max_alias_depth=32`. Aliases share their target
objects in memory and consume the target's logical weight each time they
appear. Recursive references are rejected. Catch `LimitError` for resource
limits or `YAMLError` for all library input errors. The depth limit of 100 also
applies to the expanded collection graph, including compound mapping keys.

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

Select **Workflow** and **Preview quotes** to see the proposed line changes.
**Apply quotes** updates the input and runs both parsers again. **Undo quotes**
restores the original input until you edit it or change examples. The quote
count refers to source words. One word can affect multiple paths through
aliases, or produce no difference between the two displayed loaders.
The browser text field normalizes line endings to LF. Downloads use UTF-8.

The input field accepts 65,536 UTF-16 code units. The worker has a four-second
comparison timeout and a separate startup timeout. The table shows up to 100
differences. Large outputs switch to plain text. Download the input before
reloading to keep your edits.

## Verify actual changes

After the fixture step, run `python scripts/check_edits.py` to check the quote
operation and one deterministic value edit in each eligible file. Add
`--all-values` to replace every direct, untagged, unanchored scalar value on
its own copy. The check compares the untouched prefix and suffix as bytes,
then reloads the result and compares the full stream against an independently
updated Python object. A configuration with only comments or empty collections
can be checked for quoting and unchanged rendering without a direct value edit.
