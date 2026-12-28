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
