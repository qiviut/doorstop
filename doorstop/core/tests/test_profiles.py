# SPDX-License-Identifier: LGPL-3.0-only

"""Executable checks for two documented, project-defined standards profiles."""

import json
from datetime import date
from itertools import pairwise

import pytest
import yaml

import doorstop
from doorstop import settings
from doorstop.assurance import digest, project_report
from doorstop.core.approvals import approve
from doorstop.core.policy import policy

SCOPE = "fixture/host/control-test"
TEST = "controller::below_limit"


@pytest.fixture(name="plan", params=["do-178c", "iso-26262"])
def profile_fixture(request, tmp_path, monkeypatch):
    """Exercise each plan with real YAML and simulated people and classifications."""
    monkeypatch.setattr(settings, "ADDREMOVE_FILES", False)
    aviation = request.param == "do-178c"
    level, roles = (
        ("dal", ["verification", "quality"])
        if aviation
        else ("asil", ["verification", "safety"])
    )
    spec = tmp_path / "logic.txt"
    spec.write_text("command on below lower limit")
    log = tmp_path / "test.log"
    log.write_text(f"{TEST} passed")
    receipt = tmp_path / "run.json"
    receipt.write_text(
        json.dumps(
            {
                "scope": SCOPE,
                "exit_code": 0,
                "inputs": {spec.name: digest(spec)},
                "log": {"path": log.name, "sha256": digest(log)},
                "tests": [{"name": TEST, "status": "passed", "item": "TST001"}],
            }
        )
    )
    for prefix, parent in [("SYS", None), ("SWR", "SYS"), ("TST", "SWR")]:
        location = tmp_path / prefix
        location.mkdir()
        config = {"prefix": prefix, "digits": 3, "sep": ""}
        if parent:
            config["parent"] = parent
        (location / ".doorstop.yml").write_text(
            yaml.safe_dump({"settings": config, "extensions": {"review_all": True}})
        )
        source = receipt if prefix == "TST" else spec
        record = {"scope": SCOPE, "path": source.name, "sha256": digest(source)}
        if prefix == "TST":
            record["test"] = TEST
        (location / f"{prefix}001.yml").write_text(
            yaml.safe_dump(
                {
                    "text": f"{prefix} heater case",
                    "level": 1,
                    level: "B",
                    "rationale": "Exercise the lower-bound decision.",
                    "assurance": record,
                }
            )
        )
    tree = doorstop.build(root=str(tmp_path))
    items = [tree.find_item(f"{p}001") for p in ("SYS", "SWR", "TST")]
    for upstream, downstream in pairwise(items):
        downstream.link(upstream.uid)
    for item in items:
        item.clear()
        item.review()
        for role in roles:
            approve(item, "fixture-" + role, role, date.today().isoformat(), 10)
    return request.param, level, roles


def snapshot(root, plan):
    tree = doorstop.build(root=str(root))
    return project_report(root, tree, SCOPE, {"$profile": plan[0]}, "TST")


def test_required_reviews_and_coverage(tmp_path, plan):
    graph = snapshot(tmp_path, plan)
    assert graph["graph"]["profile"] == plan[0]
    assert not graph["graph"]["findings"]
    assert [r["role"] for r in graph["nodes"][0]["approvals"]] == plan[2]
    assert graph["nodes"][-1]["test_status"] == "passed"
    (tmp_path / "test.log").write_text("changed raw outcome")
    findings = snapshot(tmp_path, plan)["graph"]["findings"]
    assert "TST001: test log: evidence digest mismatch" in findings
    assert "SYS001: no passing test trace" in findings


def test_independent_people_required(tmp_path, plan):
    item = doorstop.build(root=str(tmp_path)).find_item("SWR001")
    approvals = item.get("approvals")
    approvals[0]["reviewer"] = approvals[1]["reviewer"].upper()
    item.set("approvals", approvals)
    assert (
        "SWR001: duplicate reviewer on current revision"
        in snapshot(tmp_path, plan)["graph"]["findings"]
    )
    item.set("approvals", approvals[:1])
    assert (
        f"SWR001: missing approval for role {plan[2][1]}"
        in snapshot(tmp_path, plan)["graph"]["findings"]
    )


def test_classification_rationale_and_review_drift(tmp_path, plan):
    item = doorstop.build(root=str(tmp_path)).find_item("SWR001")
    item.set(plan[1], "X")
    item.set("rationale", "   ")
    findings = snapshot(tmp_path, plan)["graph"]["findings"]
    assert f"SWR001: invalid attribute {plan[1]}" in findings
    assert "SWR001: missing or invalid rationale" in findings
    assert "SWR001: stale approvals" in findings
    assert "TST001: suspect parent SWR001" in findings


def test_profile_cannot_be_weakened(plan):
    name, level, roles = plan
    with pytest.raises(ValueError, match="already defines"):
        policy({"$profile": name, level: ["X"]}, SCOPE, "TST")
    with pytest.raises(ValueError, match="require"):
        policy({"$profile": name}, SCOPE, None)
    rules = policy(
        {
            "$profile": name,
            "$require_rationale": False,
            "$full_review": False,
            "$review_roles": ["other"],
        },
        SCOPE,
        "TST",
    )
    assert rules["$require_rationale"] and rules["$full_review"]
    assert set(rules["$review_roles"]) == {"other", *roles}


def test_no_vacuous_test_only_pass(tmp_path, plan):
    tree = doorstop.build(root=str(tmp_path))
    for uid in ("SYS001", "SWR001"):
        tree.find_item(uid).active = False
    test = tree.find_item("TST001")
    test.derived = True
    test.links = []
    test.review()
    for role in plan[2]:
        approve(test, "fixture-" + role, role, date.today().isoformat(), 10)
    findings = snapshot(tmp_path, plan)["graph"]["findings"]
    assert "profile requires active normative requirements" in findings
    assert "TST001: no applicable requirement link" in findings


def test_no_unhashed_source_in_profiles(tmp_path, plan):
    item = doorstop.build(root=str(tmp_path)).find_item("SWR001")
    item.references = [{"type": "file", "path": "logic.txt"}]
    item.review()
    assert (
        "SWR001: logic.txt: missing reference digest"
        in snapshot(tmp_path, plan)["graph"]["findings"]
    )


@pytest.mark.parametrize(
    "attributes", [{"role": "references"}, {"role": "verifies", "enabled_by": "other"}]
)
def test_only_applicable_links_count(tmp_path, plan, attributes):
    item = doorstop.build(root=str(tmp_path)).find_item("TST001")
    item.set("link_attributes", {"SWR001": attributes})
    item.review()
    for role in plan[2]:
        approve(item, "fixture-" + role, role, date.today().isoformat(), 10)
    findings = snapshot(tmp_path, plan)["graph"]["findings"]
    assert "SWR001: no passing test trace" in findings
    assert "TST001: no applicable requirement link" in findings
