import pytest

from justyaml import DuplicateKeyError, YAMLError, audit, load_all, parse


@pytest.mark.parametrize("codec", ["utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"])
@pytest.mark.parametrize("bom", ["", "\ufeff"])
def test_quote_only_legacy_tokens(codec, bom):
    before = (
        bom + "# on: yes\r\non: [push, pull_request]\n"
        "country: &country NO  # Norway\r\n"
        "copy: *country\r"
        "keep: [true, false, !!str off, 'yes', \"Y\", !tag on, no-way]\n"
        "text: |-\r\n  on\n  yes\r\n"
        "---\n{n: OFF, key: [On, Yes, N]}\n"
    )
    after = (
        bom + '# on: yes\r\n"on": [push, pull_request]\n'
        'country: &country "NO"  # Norway\r\n'
        "copy: *country\r"
        "keep: [true, false, !!str off, 'yes', \"Y\", !tag on, no-way]\n"
        "text: |-\r\n  on\n  yes\r\n"
        '---\n{"n": "OFF", key: ["On", "Yes", "N"]}\n'
    )
    stream = parse(before.encode(codec))
    assert stream.quote_legacy_booleans() == 7
    assert stream.render() == after.encode(codec)
    assert load_all(before) == load_all(stream.render())
    assert audit(stream.render()) == []
    assert stream.quote_legacy_booleans() == 0
    assert stream.render() == after.encode(codec)
    stream.set(("country",), "SE")
    assert stream.render() == after.replace('"NO"', '"SE"').encode(codec)


def test_audit_across_documents_and_mixed_breaks():
    text = "\ufeff[yes, no, 'off', Y]\r\n...\r\ufeff---\non: &k NO\rnext: *k\n"
    assert [(w.value, w.line, w.column, w.legacy_boolean) for w in audit(text)] == [
        ("yes", 1, 2, True),
        ("no", 1, 7, False),
        ("Y", 1, 18, True),
        ("on", 4, 1, True),
        ("NO", 4, 8, False),
    ]
    stream = parse(text)
    assert stream.quote_legacy_booleans() == 5
    assert stream.render() == (
        '\ufeff["yes", "no", \'off\', "Y"]\r\n...\r\ufeff---\n"on": &k "NO"\rnext: *k\n'
    )


def test_quote_failure_does_not_commit_any_document():
    for text, error in [
        ("x: yes\n---\na: on\na: 1", DuplicateKeyError),
        ("x: &a NO\n---\ny: *a", YAMLError),
        ("[on, " + "v" * 1018 + "]: old", YAMLError),
    ]:
        stream = parse(text)
        with pytest.raises(error):
            stream.quote_legacy_booleans()
        assert stream.render() == text


def test_unchanged_and_root_documents():
    assert parse("").quote_legacy_booleans() == 0
    stream = parse("on")
    assert stream.quote_legacy_booleans() == 1
    assert stream.render() == '"on"'
    assert audit(stream.render()) == []
