import json
import runpy
import sys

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
