"""Review coverage, cross-document links and typed audit policies."""

import json
from datetime import date

import pytest
import yaml

import doorstop
from doorstop import settings
from doorstop.approve import main
from doorstop.assurance import project_report, report
from doorstop.core.approvals import approve
from doorstop.core.policy import policy
from doorstop.core.reviews import link_attributes, revision
from doorstop.core.tests.test_assurance import project


def reload_item(root, uid):
    return doorstop.build(root=str(root)).find_item(uid)


def test_full_review_is_stable_but_sensitive_to_field_names_and_types(tmp_path):
    project(tmp_path)
    config = tmp_path / ".doorstop.yml"
    with config.open("a") as source:
        source.write("extensions:\n  review_all: true\n")
    original = reload_item(tmp_path, "REQ001")
    original.set("facts", {"unit": "cm", "measure": [[1], True]})
    original.review()
    stamp = original.stamp()
    for value in [
        {"unit": "cm", "reading": [[1], True]},
        {"unit": "cm", "measure": [[1, True]]},
        {"unit": "cm", "measure": [[1], 1]},
        {"unit": "cm", "measure": [[1.0], True]},
    ]:
        item = reload_item(tmp_path, "REQ001")
        item.auto = False
        assert item.reviewed and item.stamp() == stamp
        item.set("facts", value)
        assert not item.reviewed and item.stamp() != stamp
    item.set("facts", {"measure": [[1], True], "unit": "cm"})
    assert item.reviewed
    item.set("other", "new unconfigured attribute")
    assert not item.reviewed


def test_approval_cli_and_stale_revision(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(settings, "ADDREMOVE_FILES", False)
    item = project(tmp_path)[0]
    item.set("rationale", "Enforce the permitted temperature range.")
    item.review()
    monkeypatch.chdir(tmp_path)
    args = [
        "approve",
        "REQ001",
        "--reviewer",
        "Example One",
        "--role",
        "test",
        "--minutes",
        "15",
    ]
    monkeypatch.setattr("sys.argv", args)
    assert main() == 0
    record = json.loads(capsys.readouterr().out)
    item = reload_item(tmp_path, "REQ001")
    assert record["revision"] == revision(item)
    assert record["date"] == date.today().isoformat()
    assert item.reviewed
    with pytest.raises(ValueError, match="already"):
        approve(item, " example ONE ", "quality", "2025-01-01", 12)
    approve(item, "Example Two", "quality", "2025-01-01", 12)
    item = reload_item(tmp_path, "REQ001")
    rules = {"$review_roles": ["test", "quality"], "$require_rationale": True}
    clean = report(tmp_path, [item], rules=rules)
    assert not clean["graph"]["findings"]
    assert len(clean["nodes"][0]["approvals"]) == 2
    item.set("custom", "changes the decision")
    with pytest.raises(ValueError, match="review the item"):
        approve(item, "Example One", "test", "2025-01-01", 15)
    item.review()
    stale = report(tmp_path, [item], rules=rules)
    assert "REQ001: stale approvals" in stale["graph"]["findings"]
    assert not stale["nodes"][0]["approvals"]
    approve(item, "Example One", "test", "2025-01-01", 15)
    assert len(item.get("approvals")) == 3
    assert report(tmp_path, [item], rules=rules)["graph"]["findings"] == [
        "REQ001: missing approval for role quality"
    ]


@pytest.mark.parametrize(
    "key,value",
    [
        ("date", "2025-02-29"),
        ("role", " "),
        ("reviewer", ""),
        ("effort_minutes", True),
        ("effort_minutes", 0),
        ("date", "9999-12-01"),
        ("revision", "not a revision"),
    ],
)
def test_malformed_decisions(tmp_path, key, value):
    item = project(tmp_path)[0]
    item.review()
    decision = approve(item, "Example", "test", "2025-03-14", 1)
    item.set("approvals", [{**decision, key: value}])
    assert (
        "REQ001: invalid approval record"
        in report(tmp_path, [item])["graph"]["findings"]
    )


def test_secondary_parent_and_authored_edge_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "REFORMAT", False)
    for prefix, parent in [("SYS", None), ("SWR", "SYS"), ("TST", "SWR")]:
        directory = tmp_path / prefix
        directory.mkdir()
        config = {"prefix": prefix, "sep": "", "digits": 3}
        if parent:
            config["parent"] = parent
        (directory / ".doorstop.yml").write_text(yaml.safe_dump({"settings": config}))
        (directory / f"{prefix}001.yml").write_text(f"text: {prefix}\nlevel: 1\n")
    tree = doorstop.build(root=str(tmp_path))
    system, software, test = (
        tree.find_item(uid) for uid in ("SYS001", "SWR001", "TST001")
    )
    system.review()
    software.link(system.uid)
    software.clear()
    software.review()
    test.link(system.uid)
    test.link(software.uid)
    attrs = {"role": "verifies", "include_text": True, "enabled_by": "host"}
    test.set("link_attributes", {"sys001": attrs})
    test.clear()
    test.review()
    tree = doorstop.build(root=str(tmp_path))
    system, software, test = (
        tree.find_item(uid) for uid in ("SYS001", "SWR001", "TST001")
    )
    assert tree.validate()
    assert {str(i.uid) for i in test.parent_items} == {"SWR001", "SYS001"}
    assert set(map(str, system.find_child_links(full=True))) == {"SWR001", "TST001"}
    graph = project_report(tmp_path, tree)
    assert not graph["graph"]["findings"]
    assert json.loads(json.dumps(graph))["edges"][-1]["attributes"] == attrs
    assert link_attributes(test, "SYS001") == attrs
    software.text = "Modified software parent"
    changed = project_report(tmp_path, tree)
    assert [e["target"] for e in changed["edges"] if e["suspect"]] == ["SWR001"]
    test.set("link_attributes", {"SYS001": {"role": "new"}})
    assert not test.reviewed
    test.unlink("SYS001")
    assert not test.get("link_attributes")


@pytest.mark.parametrize(
    "attributes",
    [
        {"REQ003": {"role": "verifies"}},
        {"REQ001": {"include_text": 1}},
        {"REQ001": {"foo": 1}},
        {"REQ001": {"role": " "}},
        {"REQ001": {"enabled_by": False}},
        {"REQ001": {"role": "A"}, "req1": {"role": "B"}},
        [],
    ],
)
def test_invalid_edge_attributes_are_findings(tmp_path, attributes):
    parent, child, _ = project(tmp_path)
    parent.review()
    child.link(parent.uid)
    child.set("link_attributes", attributes)
    child.clear()
    child.review()
    assert report(tmp_path, [parent, child])["graph"]["findings"]


@pytest.mark.parametrize(
    "spec",
    [
        {"min": 1},
        {"type": "number", "min": 5, "max": 2},
        {"type": "number", "min": True},
        {"type": "string", "min": 2},
        {"type": "integer", "choices": [True]},
        {"type": "boolean", "max": 3},
        {"type": "string", "min_length": -1},
        [],
    ],
)
def test_reject_invalid_policy(spec):
    with pytest.raises(ValueError):
        policy({"field": spec}, None, None)


def test_rules_are_inclusive_and_type_strict(tmp_path):
    item = project(tmp_path)[0]
    rules = {"risk": {"type": "number", "min": 1, "max": 5}}
    for value in (1, 5, 2.5, 0, 5.1, True, "3"):
        item.set("risk", value)
        item.review()
        issues = report(tmp_path, [item], rules=rules)["graph"]["findings"]
        assert bool(issues) == (
            isinstance(value, (bool, str)) or value < 1 or value > 5
        )
    item.set("risk", "  ")
    item.review()
    result = report(
        tmp_path, [item], rules={"risk": {"type": "string", "min_length": 1}}
    )
    assert "REQ001: invalid attribute risk" in result["graph"]["findings"]


@pytest.mark.parametrize("provided", [None, True])
def test_validation_cannot_grant_strong_reviews(tmp_path, monkeypatch, provided):
    monkeypatch.setattr(settings, "REFORMAT", True)
    monkeypatch.setattr(settings, "ADDREMOVE_FILES", False)
    monkeypatch.setattr(settings, "REVIEW_NEW_ITEMS", True)
    monkeypatch.setattr(settings, "STAMP_NEW_LINKS", True)
    project(tmp_path)
    config = tmp_path / ".doorstop.yml"
    with config.open("a") as source:
        source.write("extensions:\n  review_all: true\n")
    (tmp_path / "REQ002.yml").write_text(
        yaml.safe_dump(
            {
                "level": 2,
                "text": "Do not auto-approve",
                "links": [{"REQ001": provided}],
                "reviewed": provided,
            }
        )
    )
    tree = doorstop.build(root=str(tmp_path))
    list(tree.get_issues())
    child = reload_item(tmp_path, "REQ002")
    assert not child.reviewed and not child.cleared
    child.clear()
    child.review()
    child = reload_item(tmp_path, "REQ002")
    assert child.reviewed and child.cleared


def test_batch_lookup_drops_index_after_read(tmp_path, monkeypatch):
    first, _, _ = project(tmp_path)
    tree = first.tree
    with tree.indexed_child_lookup(), monkeypatch.context() as patcher:

        def unexpected_scan(*_args, **_kwargs):
            pytest.fail("batch lookup scanned the document")

        patcher.setattr(first.document, "find_item", unexpected_scan)
        assert tree.find_item("req-001") is first
        assert tree.find_item("REQ002").uid == "REQ002"
    assert tree.find_item("REQ001") is first


def test_mixed_nested_types_and_numeric_mapping_keys(tmp_path):
    item = project(tmp_path)[0]
    item.set("rationale", "Identify the decision")
    item.set("risk", {"required": True})
    item.set("codes", {1: "one"})
    item.review()
    reloaded = reload_item(tmp_path, "REQ001")
    assert reloaded.reviewed
    rules = {"risk": [{"required": 1}]}
    assert report(tmp_path, [reloaded], rules=rules)["graph"]["findings"] == [
        "REQ001: invalid attribute risk"
    ]


def test_new_projects_bind_unconfigured_attributes_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "ADDREMOVE_FILES", False)
    tree = doorstop.build(root=str(tmp_path))
    root = tree.create_document(str(tmp_path / "root"), "REQ")
    child = tree.create_document(str(tmp_path / "child"), "SWR", parent="REQ")
    for doc in (root, child):
        item = doc.add_item()
        item.text = "Tracked"
        item.set("constraints", {"minimum": 1})
        item.review()
        assert item.reviewed
        item.set("constraints", {"maximum": 1})
        assert not item.reviewed
