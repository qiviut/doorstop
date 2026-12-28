# SPDX-License-Identifier: LGPL-3.0-only

"""Verify named receipts and transitive coverage with reviewed Doorstop items."""

import json
from itertools import pairwise

import pytest

import doorstop
from doorstop.assurance import digest, report
from doorstop.core.tests.test_assurance import project

SCOPE = "sensor/host"
NAME = "sensor.test_limit"
PASS = {"name": NAME, "item": "TST001", "status": "passed"}


@pytest.fixture(name="trace")
def reviewed_trace(tmp_path):
    """Create a passing TST -> SWR -> SYS chain with separate evidence files."""
    for prefix, parent in [("SYS", ""), ("SWR", "SYS"), ("TST", "SWR")]:
        folder = tmp_path / prefix
        folder.mkdir()
        (folder / ".doorstop.yml").write_text(
            f"settings:\n  prefix: {prefix}\n  digits: 3\n  sep: ''\n"
            + (f"  parent: {parent}\n" if parent else "")
            + "attributes:\n  reviewed: [assurance]\n"
        )
        (folder / f"{prefix}001.yml").write_text(f"text: {prefix} item\nlevel: 1\n")
    tree = doorstop.build(root=str(tmp_path))
    items = [tree.find_item(uid) for uid in ("SYS001", "SWR001", "TST001")]
    spec = tmp_path / "spec.txt"
    spec.write_text("Limit the sensor reading.")
    for parent, child in pairwise(items):
        parent.set(
            "assurance", {"scope": SCOPE, "path": spec.name, "sha256": digest(spec)}
        )
        parent.review()
        child.link(parent.uid)
        child.clear()

    log = tmp_path / "run.log"
    log.write_text(f"{NAME} passed")
    source = tmp_path / "sensor.py"
    source.write_text("LIMIT = 25")
    run = {
        "scope": SCOPE,
        "log": {"path": log.name, "sha256": digest(log)},
        "inputs": {source.name: digest(source)},
        "tests": [PASS.copy()],
        "exit_code": 0,
    }
    return items, run


def audit(root, trace, name=NAME, document="TST", raw=None):
    """Review the exact receipt bytes so content errors reach the verifier."""
    items, run = trace
    path = root / "run.json"
    path.write_text(json.dumps(run) if raw is None else raw)
    record = {"scope": SCOPE, "path": path.name, "sha256": digest(path)}
    if name is not None:
        record["test"] = name
    items[-1].set("assurance", record)
    items[-1].review()
    return report(root, items, SCOPE, test_document=document)


def test_named_result_covers_both_ancestors(tmp_path, trace):
    result = audit(tmp_path, trace)
    assert result["graph"]["test_document"] == "TST"
    assert not result["graph"]["findings"]
    node = result["nodes"][-1]
    assert node["artifact"] == trace[0][-1].get("assurance")
    assert node["test_status"] == "passed"


@pytest.mark.parametrize(
    ("update", "reason"),
    [
        ({"tests": []}, "missing test results"),
        ({"tests": [None]}, "invalid test result"),
        ({"tests": [dict(PASS, name=" ")]}, "invalid test binding"),
        ({"tests": [PASS, dict(PASS, item="TST002")]}, "duplicate test binding"),
        ({"tests": [PASS, dict(PASS, name="other")]}, "duplicate test binding"),
        ({"tests": [dict(PASS, item="TST002")]}, "no matching test result"),
        ({"tests": [dict(PASS, name="other")]}, "no matching test result"),
        ({"tests": [dict(PASS, status="skipped")]}, f"test did not pass: {NAME}"),
        ({"exit_code": 1}, "test run did not exit successfully"),
        ({"exit_code": False}, "test run did not exit successfully"),
        ({"scope": "sensor/other"}, "test run scope mismatch"),
        ({"inputs": {}}, "missing test log or inputs"),
        ({"log": {"path": ""}}, "test log: invalid evidence path"),
        ({"log": {"path": "../log"}}, "test log: missing or external evidence"),
        (
            {"inputs": {"missing": ""}},
            "test input missing: missing or external evidence",
        ),
    ],
)
def test_rejected_receipt_cannot_cover_requirements(tmp_path, trace, update, reason):
    trace[1].update(update)
    result = audit(tmp_path, trace)
    node = result["nodes"][-1]
    assert node["artifact_status"] == "digest matched"
    assert node["test_status"] == reason
    assert result["graph"]["findings"] == [
        "SWR001: no passing test trace",
        "SYS001: no passing test trace",
        f"TST001: {reason}",
    ]


def test_other_failing_test_invalidates_run(tmp_path, trace):
    trace[1]["tests"].append(dict(PASS, item="TST002", name="other", status="failed"))
    result = audit(tmp_path, trace)
    assert (
        "TST001: test run contains unsuccessful results" in result["graph"]["findings"]
    )


def test_duplicate_receipt_key_rejected(tmp_path, trace):
    raw = '{"exit_code": 1, ' + json.dumps(trace[1])[1:]
    result = audit(tmp_path, trace, raw=raw)
    assert "TST001: invalid test receipt" in result["graph"]["findings"]


def test_missing_test_name(tmp_path, trace):
    result = audit(tmp_path, trace, name=None)
    assert "TST001: missing test name" in result["graph"]["findings"]


def test_absolute_log_path_rejected_despite_matching_digest(tmp_path, trace):
    trace[1]["log"]["path"] = str(tmp_path / "run.log")
    result = audit(tmp_path, trace)
    assert "TST001: test log: invalid evidence path" in result["graph"]["findings"]


@pytest.mark.parametrize(
    ("path", "label"), [("run.log", "test log"), ("sensor.py", "test input sensor.py")]
)
def test_changed_file_behind_receipt(tmp_path, trace, path, label):
    assert not audit(tmp_path, trace)["graph"]["findings"]
    (tmp_path / path).write_text("changed")
    result = report(tmp_path, trace[0], SCOPE, test_document="TST")
    assert f"TST001: {label}: evidence digest mismatch" in result["graph"]["findings"]


def test_missing_link_leaves_both_ancestors_uncovered(tmp_path, trace):
    trace[0][-1].unlink("SWR001")
    assert audit(tmp_path, trace)["graph"]["findings"] == [
        "SWR001: no passing test trace",
        "SYS001: no passing test trace",
        "TST001: no parent",
    ]


def test_suspect_link_stops_coverage_at_that_link(tmp_path, trace):
    system = trace[0][0]
    system.text = "New system requirement"
    system.review()
    assert audit(tmp_path, trace)["graph"]["findings"] == [
        "SWR001: suspect parent SYS001",
        "SYS001: no passing test trace",
    ]


def test_missing_test_document(tmp_path, trace):
    result = audit(tmp_path, trace, document="ABSENT")
    assert "ABSENT: no active normative tests" in result["graph"]["findings"]
    with pytest.raises(ValueError, match="prefix and scope"):
        report(tmp_path, trace[0], test_document="TST")


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("LIMIT_EXTRA\n# LIMIT\n", None),
        ("LIMIT_EXTRA\n", "keyword not found"),
        ("LIMIT\nLIMIT\n", "ambiguous keyword"),
    ],
)
def test_keyword_in_freshly_reviewed_file(tmp_path, text, error):
    item = project(tmp_path)[0]
    item.document.extensions["item_sha_required"] = True
    (tmp_path / "test.log").write_text(text)
    item.references = [{"path": "test.log", "type": "file", "keyword": "LIMIT"}]
    item.review()
    result = report(tmp_path, [item])
    reference = result["nodes"][0]["references"][0]
    if error:
        assert result["graph"]["findings"] == [f"REQ001: test.log: {error}"]
        assert "line" not in reference
    else:
        assert not result["graph"]["findings"]
        assert reference["line"] == 2
