import pytest

import justyaml as yaml


def test_plain_only_and_immutable_findings():
    raw = "\ufeffyes: 0644\r\nsteps: [&k 1:20, *k, 'on', !!str off]\nvalue: <<\n---\n<<: {}\n"
    tree = yaml.parse(raw)
    warnings = yaml.audit_compat(tree)
    assert [(w.kind, w.line, w.column) for w in warnings] == [
        ("legacy_boolean", 1, 1),
        ("legacy_octal", 1, 6),
        ("sexagesimal", 2, 12),
        ("merge_key", 5, 1),
    ]
    assert yaml.audit_compat(raw.encode("utf-16-le")) == warnings
    assert all(w.detail for w in warnings)
    assert yaml.audit_compat(raw, checks=[]) == []
    assert yaml.audit_compat(raw, checks="legacy_octal") == [warnings[1]]
    assert yaml.audit_compat(raw, checks=(name for name in ["merge_key", "legacy_boolean"])) == [
        warnings[0],
        warnings[-1],
    ]
    assert [w.value for w in yaml.audit(tree)] == ["yes"]
    assert tree.render() == raw
    with pytest.raises(ValueError, match="other"):
        yaml.audit_compat(raw, checks=["other"])


def test_compat_spellings_and_near_misses():
    warnings = yaml.audit_compat(
        "[-012, +0_7, 09, 0, 120:02:59, 1:60, -0:03.25, 0:05, 2026-02-01, 2026-2-1 1:23:45.0 +01:00, 2026-03-04T01:02:03Z, 2026-1-2, NO, N, true, <<]"
    )
    assert [w.value for w in warnings] == [
        "-012",
        "+0_7",
        "120:02:59",
        "-0:03.25",
        "2026-02-01",
        "2026-2-1 1:23:45.0 +01:00",
        "2026-03-04T01:02:03Z",
        "NO",
        "N",
    ]
    assert not yaml.audit_compat('!!str NO: "yes"\n"<<" : |\n  2026-01-01\n')
