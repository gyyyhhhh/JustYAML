import json
import os
import runpy
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


def test_importing_entry_point_does_not_run_the_command(monkeypatch, capsysbinary):
    monkeypatch.setattr(sys, "argv", ["module-inspector", "--help"])
    runpy.run_module("justyaml")
    assert capsysbinary.readouterr() == (b"", b"")


def invoke(monkeypatch, capsysbinary, *args):
    monkeypatch.setattr(sys, "argv", ["justyaml", *args])
    with pytest.raises(SystemExit) as result:
        runpy.run_module("justyaml", run_name="__main__")
    captured = capsysbinary.readouterr()
    return result.value.code, captured.out, captured.err


def test_file_report_and_stdout_preserve_source(monkeypatch, capsysbinary, tmp_path):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "workflow.yml"
    original = b"# skip\r\non: push\r\ncountry: NO # keep\r\n"
    path.write_bytes(original)
    code, out, err = invoke(monkeypatch, capsysbinary, path.name)
    assert code == 1 and not err
    assert out.decode().splitlines() == [
        "workflow.yml:2:1: 'on' may be read as true under YAML 1.1",
        "workflow.yml:3:10: 'NO' may be read as false under YAML 1.1",
    ]
    assert invoke(monkeypatch, capsysbinary, "--quote", path.name) == (
        0,
        b'# skip\r\n"on": push\r\ncountry: "NO" # keep\r\n',
        b"",
    )
    assert path.read_bytes() == original


def test_stdin_modes(monkeypatch, capsysbinary, tmp_path):
    path = tmp_path / "config"
    path.write_bytes("name: 'no'\n".encode("utf-16"))
    with path.open("r", encoding="utf-16") as stream:
        monkeypatch.setattr(sys, "stdin", stream)
        assert invoke(monkeypatch, capsysbinary) == (0, b"", b"")
        stream.seek(0)
        assert invoke(monkeypatch, capsysbinary, "--quote", "-") == (0, path.read_bytes(), b"")


def test_cli_rejects_bad_input_before_writing(monkeypatch, capsysbinary, tmp_path):
    monkeypatch.chdir(tmp_path)
    for data in (None, b"x: 1\nx: 2", b"x: [", b"x: *missing"):
        if data is not None:
            (tmp_path / "bad.yml").write_bytes(data)
        code, out, err = invoke(monkeypatch, capsysbinary, "--quote", "bad.yml")
        assert code == 2 and not out and err.startswith(b"bad.yml: ")


@pytest.mark.parametrize("options", [(), ("--quote",)])
def test_cli_reports_the_first_invalid_document(monkeypatch, capsysbinary, tmp_path, options):
    path = tmp_path / "input.yml"
    path.write_bytes(b"key: on\nx: *missing\n---\nbad: [")
    code, out, err = invoke(monkeypatch, capsysbinary, *options, str(path))
    assert code == 2 and not out
    assert b"Unknown alias at line 2, column 4" in err


def test_json_report_is_one_complete_result(monkeypatch, capsysbinary, tmp_path):
    path = tmp_path / "雪.yml"
    path.write_bytes("# hi\r\n🌸: NO\n---\non: [yes]".encode("utf-16"))
    code, out, err = invoke(monkeypatch, capsysbinary, "--json", str(path))
    assert code == 1 and not err
    assert json.loads(out) == {
        "file": str(path),
        "error": None,
        "findings": [
            {"line": 2, "column": 4, "value": "NO", "legacy_boolean": False},
            {"line": 4, "column": 1, "value": "on", "legacy_boolean": True},
            {"line": 4, "column": 6, "value": "yes", "legacy_boolean": True},
        ],
    }
    path.write_bytes(b"a: true\n")
    code, out, err = invoke(monkeypatch, capsysbinary, "--json", str(path))
    assert code == 0 and not err
    assert json.loads(out) == {"file": str(path), "error": None, "findings": []}


def test_json_errors_are_structured_and_never_partial(monkeypatch, capsysbinary, tmp_path):
    path = tmp_path / "inputs.yml"
    code, out, err = invoke(monkeypatch, capsysbinary, "--json", str(path))
    assert code == 2 and not err
    assert json.loads(out)["error"]["type"] == "FileNotFoundError"
    path.write_bytes(b"on: yes\n---\nx: 1\nx: 2\n")
    code, out, err = invoke(monkeypatch, capsysbinary, "--json", str(path))
    assert code == 2 and not err
    report = json.loads(out)
    assert report["findings"] == []
    assert report["error"] == {
        "type": "DuplicateKeyError",
        "message": "Duplicate mapping key at line 4, column 1",
        "line": 4,
        "column": 1,
    }
    code, out, err = invoke(monkeypatch, capsysbinary, "--json", "--quote", str(path))
    assert code == 2 and err and not out


def test_multiple_inputs_continue_after_errors(monkeypatch, capsysbinary, tmp_path):
    monkeypatch.chdir(tmp_path)
    Path("bad").write_bytes(b"key: [")
    Path("warn").write_bytes(b"key: yes\n")
    Path("ok").write_bytes(b"a: true")
    args = ["bad", "warn", "ok"]
    code, out, err = invoke(monkeypatch, capsysbinary, *args)
    assert code == 2 and out.startswith(b"warn:1:6: 'yes'") and err.startswith(b"bad: ")
    code, out, err = invoke(monkeypatch, capsysbinary, "bad", "--json", "warn", "ok")
    report = json.loads(out)
    assert code == report["exit_code"] == 2 and not err
    assert [r["file"] for r in report["files"]] == args
    assert report["files"][0]["error"]["type"] == "YAMLError"
    assert report["files"][1]["findings"][0]["value"] == "yes"
    assert report["files"][2] == {"file": "ok", "findings": [], "error": None}
    assert invoke(monkeypatch, capsysbinary, "warn", "ok")[0] == 1
    assert invoke(monkeypatch, capsysbinary, "--validate", "warn", "ok") == (0, b"", b"")
    code, out, err = invoke(monkeypatch, capsysbinary, "--validate", "--json", *args)
    assert code == 2 and not err
    assert [r["valid"] for r in json.loads(out)["files"]] == [False, True, True]


@pytest.mark.parametrize("codec", ["utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"])
def test_preview_apply_and_no_write(monkeypatch, capsysbinary, tmp_path, codec):
    monkeypatch.chdir(tmp_path)
    text = "\ufeffon: push\r\ncountry: NO # 雪\nend: yes"
    path = Path("file.yml")
    data = text.encode(codec)
    path.write_bytes(data)
    mode = stat.S_IMODE(path.stat().st_mode)
    code, out, err = invoke(monkeypatch, capsysbinary, "--quote", "--diff", path.name)
    assert code == 1 and not err and path.read_bytes() == data
    assert out.startswith(b"--- file.yml\n+++ file.yml\n@@ -1,3 +1,3 @@\n")
    assert "-country: NO # 雪\n" in out.decode() and b'+"on": push\n' in out
    assert out.count(b"\\ No newline at end of file") == 2
    assert invoke(monkeypatch, capsysbinary, "--quote", "-i", path.name) == (0, b"", b"")
    assert path.read_bytes() == '\ufeff"on": push\r\ncountry: "NO" # 雪\nend: "yes"'.encode(codec)
    assert stat.S_IMODE(path.stat().st_mode) == mode
    old = path.stat().st_mtime_ns
    monkeypatch.setattr(
        os, "replace", lambda *args: pytest.fail("Tried to rewrite an unchanged file")
    )
    assert invoke(monkeypatch, capsysbinary, "--quote", "--in-place", path.name) == (0, b"", b"")
    assert invoke(monkeypatch, capsysbinary, "--quote", "--diff", path.name) == (0, b"", b"")
    assert old == path.stat().st_mtime_ns
    assert list(Path.cwd().iterdir()) == [path.resolve()]


def test_atomic_batch_is_per_file(monkeypatch, capsysbinary, tmp_path):
    monkeypatch.chdir(tmp_path)
    Path("invalid").write_bytes(b"x: *missing")
    Path("good").write_bytes(b"x: on\r")
    code, out, err = invoke(monkeypatch, capsysbinary, "--quote", "-i", "invalid", "good")
    assert code == 2 and not out and err.startswith(b"invalid: ")
    assert Path("good").read_bytes() == b'x: "on"\r'
    assert Path("invalid").read_bytes() == b"x: *missing"


@pytest.mark.parametrize("problem", ["replace", "concurrent", "link"])
def test_write_failures_leave_no_tempfile(monkeypatch, capsysbinary, tmp_path, problem):
    from justyaml import cli

    path = tmp_path / "a.yml"
    data = b"x: on"
    path.write_bytes(data)

    def broken_replace(source, dest):
        assert source.parent == dest.parent == tmp_path
        assert source.read_bytes() == b'x: "on"'
        raise PermissionError("blocked")

    def edit_during_save(fd):
        path.write_bytes(b"other editor")

    if problem == "replace":
        monkeypatch.setattr(os, "replace", broken_replace)
    elif problem == "concurrent":
        monkeypatch.setattr(cli.os, "fsync", edit_during_save)
    else:
        monkeypatch.setattr(Path, "lstat", lambda self: SimpleNamespace(st_mode=stat.S_IFLNK))
    code, out, err = invoke(monkeypatch, capsysbinary, "-i", "--quote", str(path))
    assert code == 2 and err and not out
    assert path.read_bytes() == (b"other editor" if problem == "concurrent" else data)
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize(
    "options",
    [
        ["--quote", "-i"],
        ["--quote", "-i", "some.yml", "-"],
        ["--diff"],
        ["-i", "some.yml"],
        ["--quote", "--diff", "-i", "some.yml"],
        ["--validate", "--events"],
        ["--events", "--json"],
        ["--quote", "a", "b"],
        ["--to-json", "a", "b"],
        ["-", "-"],
    ],
)
def test_incompatible_combinations(monkeypatch, capsysbinary, options):
    code, out, err = invoke(monkeypatch, capsysbinary, *options)
    assert code == 2 and not out and err


def test_events_require_syntax_while_validate_checks_semantics(monkeypatch, capsysbinary, tmp_path):
    from justyaml import events

    path = tmp_path / "syntax.yaml"
    for raw in (b"x: *unknown", b"word: a\nword: b", b"x: !!bool maybe"):
        path.write_bytes(raw)
        code, out, err = invoke(monkeypatch, capsysbinary, "--events", str(path))
        assert code == 0 and not err and out.decode().splitlines() == list(events(raw))
        code, out, err = invoke(monkeypatch, capsysbinary, "--validate", "--json", str(path))
        assert code == 2 and not err
        result = json.loads(out)
        assert not result["valid"] and result["error"]["column"] > 0
    path.write_bytes(b"x: 1\n---\n[")
    code, out, err = invoke(monkeypatch, capsysbinary, "--events", str(path))
    assert code == 2 and not out and err


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("", []),
        ("--- 1\n--- false", [1, False]),
        ("{on: 1, 42: 2.0, true: NO, null: 雪}", {"on": 1, "42": 2.0, "true": "NO", "null": "雪"}),
        ("a: &x [1, 2]\nb: *x", {"a": [1, 2], "b": [1, 2]}),
    ],
)
def test_to_json(monkeypatch, capsysbinary, tmp_path, raw, expected):
    path = tmp_path / "input.yaml"
    path.write_bytes(raw.encode())
    code, out, err = invoke(monkeypatch, capsysbinary, "--to-json", str(path))
    assert code == 0 and not err and json.loads(out) == expected
    assert out.endswith(b"\n")


@pytest.mark.parametrize(
    "bad", [".inf", ".nan", ".inf: x", "1: x\n'1': y", "[a, b]: 1", "a: *missing"]
)
def test_to_json_reports_lossy_conversions(monkeypatch, capsysbinary, tmp_path, bad):
    path = tmp_path / "invalid.yaml"
    path.write_bytes(bad.encode())
    code, out, err = invoke(monkeypatch, capsysbinary, "--to-json", str(path))
    assert code == 2 and not out and err


def test_bounded_json_output(monkeypatch, capsysbinary, tmp_path):
    from justyaml import cli

    path = tmp_path / "expanded"
    path.write_bytes(b"[&s abcdefghijklmnop, *s, *s, *s]")
    monkeypatch.setattr(cli, "MAX_SIZE", 40)
    code, out, err = invoke(monkeypatch, capsysbinary, "--to-json", str(path))
    assert code == 2 and not out and b"size limit" in err


def test_diff_counts_only_physical_lines(monkeypatch, capsysbinary, tmp_path):
    path = tmp_path / "stream.yml"
    path.write_bytes('key: "a\u2028b\u0085c"\r\nflag: YES\r\n'.encode())
    code, out, err = invoke(monkeypatch, capsysbinary, "--quote", "--diff", str(path))
    assert code == 1 and not err
    assert out.endswith(
        '@@ -1,2 +1,2 @@\n key: "a\u2028b\u0085c"\n-flag: YES\n+flag: "YES"\n'.encode()
    )


def test_compat_directory(monkeypatch, capsysbinary, tmp_path):
    monkeypatch.chdir(tmp_path)
    for folder in [".github/workflows", ".git/private", "config", "empty"]:
        Path(folder).mkdir(parents=True)
    Path(".github/workflows/test.YML").write_bytes(b"mode: on\n")
    Path(".git/private/data.yaml").write_text("[broken")
    Path("config/a.yaml").write_text("mask: 0644\n")
    Path("config/z.yml").write_text("clean: 2\n")
    Path("config/skip.txt").write_text("invalid: [")
    code, out, err = invoke(monkeypatch, capsysbinary, "--compat", "--json", ".")
    files = json.loads(out)["files"]
    assert code == 1 and not err
    assert [Path(row["file"]).as_posix() for row in files] == [
        ".github/workflows/test.YML",
        "config/a.yaml",
        "config/z.yml",
    ]
    assert files[1]["findings"][0]["kind"] == "legacy_octal"
    assert files[1]["findings"][0]["column"] == 7
    code, out, err = invoke(monkeypatch, capsysbinary, ".github/workflows", "--compat")
    assert code == 1 and b"legacy_boolean" in out
    assert invoke(monkeypatch, capsysbinary, "--compat", "config/z.yml") == (0, b"", b"")
    assert invoke(monkeypatch, capsysbinary, "--compat", "missing")[0] == 2
    assert invoke(monkeypatch, capsysbinary, "--validate", ".")[0] == 0
    assert json.loads(invoke(monkeypatch, capsysbinary, "--json", "empty")[1]) == {
        "files": [],
        "exit_code": 0,
    }
    assert invoke(monkeypatch, capsysbinary, "--quote", "--in-place", ".github/workflows")[0] == 0
    assert Path(".github/workflows/test.YML").read_bytes() == b'mode: "on"\n'


@pytest.mark.parametrize(
    "options",
    [
        ["--format", "--indent", "0"],
        ["--sort-keys"],
        ["--multiline", "block"],
        ["--format", "--json"],
        ["--format", "."],
        ["--events", "."],
        ["--quote", "."],
        ["--format", "a", "b"],
    ],
)
def test_format_option_errors(monkeypatch, capsysbinary, options):
    code, out, err = invoke(monkeypatch, capsysbinary, *options)
    assert code == 2 and not out and err


def test_format_cli(monkeypatch, capsysbinary, tmp_path):
    import justyaml as yaml
    from justyaml import cli

    source = tmp_path / "text.yaml"
    raw = b'{"z":4.0,"a":{"text":"hello\\nworld"}}\r\n--- [x, 2]'
    source.write_bytes(raw)
    args = ["--format", "--indent", "4", "--multiline", "block", "--sort-keys", str(source)]
    code, out, err = invoke(monkeypatch, capsysbinary, *args)
    assert not code and not err
    assert out == b"a:\n    text: |-\n        hello\n        world\nz: 4.0e0\n---\n- x\n- 2\n"
    assert yaml.load_all(out) == yaml.load_all(raw)
    assert type(yaml.load_all(out)[0]["z"]) is float
    assert source.read_bytes() == raw
    assert (
        b"text: |-" in invoke(monkeypatch, capsysbinary, "--format", "--multiline", str(source))[1]
    )
    assert (
        b"text: |-" in invoke(monkeypatch, capsysbinary, str(source), "--format", "--multiline")[1]
    )
    monkeypatch.setattr(cli, "MAX_SIZE", len(out) - 1)
    code, out, err = invoke(monkeypatch, capsysbinary, *args)
    assert code == 2 and not out and b"Output size" in err
    source.write_bytes(b"x: 1\n---\n[")
    code, out, err = invoke(monkeypatch, capsysbinary, "--format", str(source))
    assert code == 2 and not out and err


def test_end_of_options_is_respected(monkeypatch, capsysbinary, tmp_path):
    monkeypatch.chdir(tmp_path)
    Path("--multiline").write_bytes(b"ok")
    assert invoke(monkeypatch, capsysbinary, "--", "--multiline", "missing")[0] == 2


def test_directory_scan_does_not_cross_junctions(monkeypatch, tmp_path):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from unittest.mock import Mock

    from justyaml import cli

    entry = Mock(name="directory junction")
    entry.name = "loop"
    entry.is_dir.return_value = True
    entry.stat.return_value = SimpleNamespace(st_reparse_tag=123)
    scan = Mock(side_effect=[nullcontext([entry])])
    monkeypatch.setattr(cli.stat, "IO_REPARSE_TAG_MOUNT_POINT", 123, raising=False)
    monkeypatch.setattr(cli.os, "scandir", scan)
    assert cli.discover([str(tmp_path)], False) == []
    scan.assert_called_once_with(str(tmp_path))
    entry.stat.assert_called_once_with(follow_symlinks=False)
