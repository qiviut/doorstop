"""Exercise the report with actual Doorstop documents on disk."""

import json
from pathlib import Path

import pytest
import yaml

import doorstop
from doorstop.assurance import changes, digest, main, report
from doorstop.common import import_path_as_module
from doorstop.core.config_loader import load_config


def project(root):
    (root / ".doorstop.yml").write_text(
        "settings:\n  prefix: REQ\n  digits: 3\n  sep: ''\n"
        "attributes:\n  reviewed: [assurance, risk]\n"
    )
    artifact = root / "test.log"
    artifact.write_text("result")
    record = {"scope": "build/target", "path": "test.log", "sha256": digest(artifact)}
    for number in (1, 2, 3):
        (root / f"REQ00{number}.yml").write_text(
            yaml.safe_dump(
                {
                    "text": f"Requirement {number}",
                    "level": number,
                    "risk": 1,
                    "assurance": record,
                }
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


def test_mixed_case_link_resolves_to_canonical_uid(tmp_path):
    parent, child, _ = project(tmp_path)
    parent.review()
    child.link("req001")
    child.clear()
    child.review()
    snapshot = report(tmp_path, [parent, child])
    assert snapshot["graph"]["findings"] == []
    assert [edge["target"] for edge in snapshot["edges"]] == ["REQ001"]


def test_unknown_external_and_missing(tmp_path):
    a, b, c = project(tmp_path)
    b.set("assurance", {"scope": "other", "path": "../outside"})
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
    a, b, c = project(tmp_path)
    before = report(tmp_path, [a, b])
    a.set("other", "new data")
    after = report(tmp_path, [a, c])
    assert list(changes(before, after)) == [
        "REQ001: changed",
        "REQ002: removed",
        "REQ003: added",
    ]


def test_baseline_policy_and_nested_config(tmp_path, monkeypatch, capsys):
    for item in project(tmp_path):
        item.review()
    cfg = tmp_path / ".doorstop.yml"
    cfg.write_text(
        cfg.read_text().split("attributes:")[0]
        + "attributes: !include attributes.yaml\n"
    )
    (tmp_path / "attributes.yaml").write_text("reviewed: !include keys.yaml\n")
    keys = tmp_path / "keys.yaml"
    keys.write_text("[assurance, risk]\n")
    monkeypatch.chdir(tmp_path)
    policy = tmp_path / "policy.json"
    policy.write_text('{"risk":[1]}')
    args = ["audit", "--rules", str(policy)]
    monkeypatch.setattr("sys.argv", args)
    assert main() == 0
    baseline = tmp_path / "approved.json"
    baseline.write_text(capsys.readouterr().out)
    monkeypatch.setattr("sys.argv", args + ["--baseline", str(baseline)])
    assert main() == 0
    capsys.readouterr()
    keys.write_text("[assurance, risk] # changed\n")
    policy.write_text('{"risk":[1,2]}')
    assert main() == 1
    assert json.loads(capsys.readouterr().out)["graph"]["findings"] == [
        "audit rules changed",
        "document configuration changed",
    ]


def test_configuration_cycle_has_actionable_error(tmp_path):

    config = tmp_path / ".doorstop.yml"
    config.write_text("attributes: !include attrs.yaml\n")
    (tmp_path / "attrs.yaml").write_text("defaults: !include .doorstop.yml\n")
    with pytest.raises(doorstop.DoorstopError, match="cyclic include"):
        load_config(config.read_text(), config)


def test_native_reference_drift_is_not_an_item_edit(tmp_path):
    item = project(tmp_path)[0]
    evidence_file = tmp_path / "test.log"
    item.document.extensions["item_sha_required"] = True
    item.references = [{"path": "test.log", "type": "file"}]
    item.review()
    before = report(tmp_path, [item])
    assert not before["graph"]["findings"]
    evidence_file.write_bytes(b"external measurement")
    after = report(tmp_path, [item])
    assert before["nodes"][0]["sha256"] == after["nodes"][0]["sha256"]
    assert after["graph"]["findings"] == ["REQ001: test.log: evidence digest mismatch"]
    assert evidence_file.read_bytes() == b"external measurement"
    evidence_file.unlink()
    assert report(tmp_path, [item])["graph"]["findings"] == [
        "REQ001: test.log: missing or external evidence"
    ]


def test_required_reference_without_digest_fails_closed(tmp_path):
    item = project(tmp_path)[0]
    item.references = [{"path": "test.log", "type": "file"}]
    item.review()
    assert not report(tmp_path, [item])["graph"]["findings"]
    item.document.extensions["item_sha_required"] = True
    assert report(tmp_path, [item])["graph"]["findings"] == [
        "REQ001: test.log: missing reference digest"
    ]


def test_sample_validator_preserves_external_changes(tmp_path):
    root = Path(__file__).resolve().parents[3]
    plugin = import_path_as_module(str(root / "reqs/ext/.req_sha_item_validator.py"))
    item = project(tmp_path)[0]
    item.document.extensions["item_sha_required"] = True
    artifact = tmp_path / "test-modified.file"
    artifact.write_bytes(b"original")
    item.references = [{"path": artifact.name, "type": "file"}]
    item.review()
    assert not list(plugin.item_validator(item))
    original_item = Path(item.path).read_bytes()
    artifact.write_bytes(b"external change")
    warnings = list(plugin.item_validator(item))
    assert len(warnings) == 1
    assert "digest mismatch" in str(warnings[0])
    assert artifact.read_bytes() == b"external change"
    assert Path(item.path).read_bytes() == original_item


def test_reviewed_fields_round_trip_without_whitespace_changes(tmp_path):
    """Long machine-readable strings must survive the YAML literal block format."""
    parent, child, _ = project(tmp_path)
    record = {
        "scope": "isolette/" + "1" * 40 + "/x86_64-unknown-linux-gnu/rust/manual",
        "path": "crates/" + "long_module/" * 8 + "src/component.rs",
        "test": "test::" + "manual_GUMBOX_unit_tests::" * 2 + "test_compute_REQ_MHS_2",
        "notes": ["  preserve this\nexact text\n\n", " x " * 50],
    }
    parent.set("assurance", record)
    parent.review()
    child.link(parent.uid)
    child.clear()
    child.review()
    for _ in range(2):
        tree = doorstop.build(root=str(tmp_path))
        parent, child = (tree.find_item(uid) for uid in ("REQ001", "REQ002"))
        assert parent.get("assurance") == record
        assert parent.reviewed and child.cleared and child.reviewed
        parent.save()
