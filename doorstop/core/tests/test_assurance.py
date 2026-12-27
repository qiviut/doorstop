"""Exercise the report with actual Doorstop documents on disk."""

import json
import pytest
import yaml
import doorstop
from doorstop.assurance import digest, report, main


def project(root):
    (root / ".doorstop.yml").write_text(
        "settings:\n  prefix: REQ\n  digits: 3\n  sep: ''\n"
        "attributes:\n  reviewed: [assurance, risk]\n"
    )
    artifact = root / "test.log"
    artifact.write_text("result")
    record = dict(scope="build/target", path="test.log", sha256=digest(artifact))
    for number in (1, 2, 3):
        (root / f"REQ00{number}.yml").write_text(
            yaml.safe_dump(
                dict(
                    text=f"Requirement {number}", level=number, risk=1, assurance=record
                )
            )
        )
    tree = doorstop.build(root=str(root))
    return list(next(iter(tree)).items)


def test_scoped_review(tmp_path):
    a, b, c = project(tmp_path)
    for item in [a, b]:
        item.review()
        c.link(item.uid)
    c.clear()
    c.review()

    def snapshot():
        return report(tmp_path, [c, b, a], "build/target", {"risk": [1]})

    before = snapshot()
    assert not before["graph"]["findings"]
    assert [e["target"] for e in before["edges"]] == ["REQ001", "REQ002"]
    assert json.dumps(before) == json.dumps(snapshot())
    a.set("risk", 2)
    after = snapshot()
    assert after["nodes"][0]["sha256"] != before["nodes"][0]["sha256"]
    assert "REQ001: invalid attribute risk" in after["graph"]["findings"]
    assert "REQ001: unreviewed" in after["graph"]["findings"]
    assert after["edges"][0]["suspect"]
    (tmp_path / "test.log").write_text("changed")
    assert "REQ002: evidence digest mismatch" in snapshot()["graph"]["findings"]


def test_unknown_external_and_missing(tmp_path):
    a, b, c = project(tmp_path)
    b.set("assurance", dict(scope="other", path="../outside"))
    c.link("REQ999")
    findings = report(tmp_path, [a, b, c], "other")["graph"]["findings"]
    assert "REQ001: unknown scope" in findings
    assert "REQ002: missing or external evidence" in findings
    assert "REQ003: missing parent REQ999" in findings
    with pytest.raises(ValueError, match="duplicate"):
        report(tmp_path, [a, a])


def test_cycle(tmp_path):
    a, b, _ = project(tmp_path)
    a.link(b.uid)
    b.link(a.uid)
    assert any(
        f.startswith("cycle:") for f in report(tmp_path, [a, b])["graph"]["findings"]
    )


def test_reject_tags(monkeypatch):
    monkeypatch.setattr("sys.argv", ["audit", "--diff", "main", "HEAD"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2


def test_baseline_includes_unconfigured_attributes_and_deletions(tmp_path):
    from doorstop.assurance import changes

    a, b, c = project(tmp_path)
    before = report(tmp_path, [a, b])
    a.set("other", "new data")
    after = report(tmp_path, [a, c])
    assert list(changes(before, after)) == [
        "REQ001: changed",
        "REQ002: removed",
        "REQ003: added",
    ]
