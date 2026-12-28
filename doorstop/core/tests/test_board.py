# SPDX-License-Identifier: LGPL-3.0-only

"""Exercise staged board exchange with on-disk reviewed requirements."""

import json
from pathlib import Path

import pytest
import yaml

import doorstop
from doorstop.assurance import project_report
from doorstop.board import exchange, main
from doorstop.core.approvals import approve
from doorstop.core.tests.test_assurance import project
from doorstop.core.transactions import replace_batch
from doorstop.core.verification import digest

SCOPE = "build/target"


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def files(root):
    return {file.name: file.read_bytes() for file in root.glob("*.yml")}


def report(root):
    return project_report(root, doorstop.build(root=str(root)), SCOPE)


@pytest.fixture(name="baseline")
def reviewed_project(tmp_path):
    first, second, child = project(tmp_path)
    first.review()
    second.review()
    child.link(first.uid)
    child.clear()
    child.review()
    original = report(tmp_path)
    assert not original["graph"]["findings"]
    write(tmp_path / "original.json", original)
    return original


def propose(root, candidate, apply=None):
    path = root / "edited.json"
    write(path, candidate)
    return exchange(root, root / "original.json", path, apply=apply)


def native(graph):
    return {
        "format": "northstar-board",
        "version": 1,
        "graph": {
            "attributes": graph["graph"],
            "directed": True,
            "multigraph": False,
            "nodes": [
                {
                    "id": str(index),
                    "externalId": node["id"],
                    "label": node["label"],
                    "attributes": {k: v for k, v in node.items() if k != "id"},
                }
                for index, node in enumerate(graph["nodes"])
            ],
            "edges": [
                {
                    "id": "a",
                    "from": "2",
                    "to": "0",
                    "rel": "traces to",
                    "attributes": {"label": "traces to", "suspect": False},
                }
            ],
        },
    }


def test_native_preview_and_apply(tmp_path, baseline):
    candidate = native(baseline)
    nodes = candidate["graph"]["nodes"]
    nodes[0]["label"] = "REQ001 | Replacement requirement"
    candidate["graph"]["edges"].append(
        {"id": "b", "from": "2", "to": "1", "rel": "", "provisional": True}
    )
    before = files(tmp_path)
    result = propose(tmp_path, candidate)
    assert not result["applied"]
    assert files(tmp_path) == before
    assert result["changes"] == [
        {
            "uid": "REQ001",
            "added": [],
            "removed": [],
            "text": {"before": "Requirement 1", "after": "Replacement requirement"},
        },
        {"uid": "REQ003", "added": ["REQ002"], "removed": []},
    ]
    assert propose(tmp_path, candidate, result["preview_id"])["applied"]
    assert files(tmp_path)["REQ002.yml"] == before["REQ002.yml"]
    after = report(tmp_path)
    assert after["nodes"][0]["text"] == "Replacement requirement"
    assert [node["artifact"] for node in after["nodes"]] == [
        node["artifact"] for node in baseline["nodes"]
    ]
    assert after["graph"]["findings"] == [
        "REQ001: unreviewed",
        "REQ003: suspect parent REQ001",
        "REQ003: suspect parent REQ002",
        "REQ003: unreviewed",
    ]
    with pytest.raises(ValueError, match="stale"):
        propose(tmp_path, candidate, result["preview_id"])


def test_cli_remove_and_replace(tmp_path, baseline, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    baseline["nodes"][1]["text"] = "Requirement B"
    baseline["edges"] = [{"source": "REQ003", "target": "REQ002", "rel": "traces to"}]
    write(tmp_path / "edited.json", baseline)
    cmd = ["board", "original.json", "edited.json"]
    monkeypatch.setattr("sys.argv", cmd)
    main()
    response = json.loads(capsys.readouterr().out)
    assert response["changes"][1] == {
        "uid": "REQ003",
        "added": ["REQ002"],
        "removed": ["REQ001"],
    }
    monkeypatch.setattr("sys.argv", cmd + ["--apply", response["preview_id"]])
    main()
    assert json.loads(capsys.readouterr().out)["applied"]
    assert [e["target"] for e in report(tmp_path)["edges"]] == ["REQ002"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("id", "OTHER001"),
        ("text", "  "),
        ("reviewed", 1),
        ("sha256", "bad"),
        ("path", "REQ002.yml"),
        ("artifact", {}),
        ("approvals", []),
        ("label", "New label"),
    ],
)
def test_read_only_fields(tmp_path, baseline, field, value):
    before = files(tmp_path)
    baseline["nodes"][0][field] = value
    with pytest.raises(ValueError):
        propose(tmp_path, baseline)
    assert files(tmp_path) == before


def test_reject_invalid_native_labels_and_ids(tmp_path, baseline):
    proposal = native(baseline)
    proposal["graph"]["nodes"][0]["label"] = "REQ002 | Changed"
    with pytest.raises(ValueError, match="rename"):
        propose(tmp_path, proposal)
    proposal = native(baseline)
    proposal["graph"]["nodes"][1]["id"] = "0"
    with pytest.raises(ValueError, match="internal node"):
        propose(tmp_path, proposal)
    proposal = native(baseline)
    proposal["graph"]["edges"][0]["rel"] = "implements"
    with pytest.raises(ValueError, match="relabel"):
        propose(tmp_path, proposal)


@pytest.mark.parametrize(
    "edge,reason",
    [
        ({"source": "REQ001", "target": "REQ003"}, "cycle"),
        ({"source": "REQ001", "target": "REQ001"}, "cycle"),
        ({"source": "REQ003", "target": "REQ001"}, "duplicate"),
        ({"source": "REQ003", "target": "REQ002", "suspect": False}, "metadata"),
        ({"source": "REQ003", "target": "MISSING"}, "endpoint"),
    ],
)
def test_invalid_topology(tmp_path, baseline, edge, reason):
    baseline["edges"].append(edge)
    with pytest.raises(ValueError, match=reason):
        propose(tmp_path, baseline)


@pytest.mark.parametrize("drift", ["proposal", "item", "log", "config", "baseline"])
def test_revalidate_at_apply(tmp_path, baseline, drift):
    baseline["nodes"][0]["text"] = "A new proposed requirement"
    result = propose(tmp_path, baseline)
    if drift == "proposal":
        baseline["nodes"][0]["text"] = "An unpreviewed edit"
    elif drift == "baseline":
        forged = report(tmp_path)
        forged["edges"][0]["suspect"] = 0
        write(tmp_path / "original.json", forged)
    else:
        file = (
            tmp_path
            / {"item": "REQ002.yml", "log": "test.log", "config": ".doorstop.yml"}[
                drift
            ]
        )
        file.write_bytes(file.read_bytes() + b"\n")
    before = files(tmp_path)
    with pytest.raises(ValueError, match="preview|stale"):
        propose(tmp_path, baseline, result["preview_id"])
    assert files(tmp_path) == before


def test_untouched_board_has_no_edits(tmp_path, baseline):
    before = files(tmp_path)
    baseline["nodes"].reverse()
    assert not propose(tmp_path, baseline)["changes"]
    assert files(tmp_path) == before


def test_batch_rolls_back_and_preserves_external_version(tmp_path):
    tmp_path = tmp_path.resolve()
    first: Path = tmp_path / "first"
    second = tmp_path / "second"
    first.write_bytes(b"original")
    second.write_bytes(b"external")
    with pytest.raises(ValueError, match="concurrent change"):
        replace_batch([(first, b"original", b"updated"), (second, b"missing", b"new")])
    assert first.read_bytes() == b"original"
    assert second.read_bytes() == b"external"
    assert not list(tmp_path.glob(".ds-stage-*"))


@pytest.mark.usefixtures("baseline")
def test_link_metadata_and_decisions_preserved(tmp_path):
    child = doorstop.build(root=str(tmp_path)).find_item("REQ003")
    child.set("link_attributes", {"REQ001": {"role": "verifies", "include_text": True}})
    child.set("rationale", "Check the low temperature response.")
    child.review()
    decision = approve(child, "Verifier", "quality", "2025-01-01", 10)
    graph = report(tmp_path)
    assert not graph["graph"]["findings"]
    write(tmp_path / "original.json", graph)
    with pytest.raises(ValueError, match="attributes"):
        propose(tmp_path, {**graph, "edges": []})
    graph["nodes"][2]["text"] = "Changed after approval"
    token = propose(tmp_path, graph)["preview_id"]
    assert propose(tmp_path, graph, token)["applied"]
    item = doorstop.build(root=str(tmp_path)).find_item("REQ003")
    assert item.get("approvals") == [decision]
    assert item.get("link_attributes") == child.get("link_attributes")
    assert item.get("rationale") == child.get("rationale")
    assert "REQ003: stale approvals" in report(tmp_path)["graph"]["findings"]


def test_markdown_replacement(tmp_path):
    (tmp_path / ".doorstop.yml").write_text(
        "settings:\n  prefix: REQ\n  sep: ''\n  digits: 3\n  itemformat: markdown\n"
    )
    path = tmp_path / "REQ001.md"
    path.write_text("---\nlevel: 1\n---\n# Header\n\nOriginal text\n")
    item = doorstop.build(root=str(tmp_path)).find_item("REQ001")
    item.review()
    graph = project_report(tmp_path, doorstop.build(root=str(tmp_path)))
    write(tmp_path / "original.json", graph)
    graph["nodes"][0]["text"] = "Another paragraph.\n\nMore details."
    token = propose(tmp_path, graph)["preview_id"]
    assert propose(tmp_path, graph, token)["applied"]
    updated = doorstop.build(root=str(tmp_path)).find_item("REQ001")
    assert str(updated.header) == "Header"
    assert str(updated.text) == graph["nodes"][0]["text"]
    assert not updated.reviewed


def test_forbid_last_required_parent(tmp_path):
    for prefix, parent in [("SYS", ""), ("SWR", "SYS")]:
        directory = tmp_path / prefix
        directory.mkdir()
        (directory / ".doorstop.yml").write_text(
            f"settings:\n  prefix: {prefix}\n  sep: ''\n  digits: 3\n"
            + ("  parent: SYS\n" if parent else "")
        )
        (directory / f"{prefix}001.yml").write_text(f"level: 1\ntext: Item {prefix}\n")
    tree = doorstop.build(root=str(tmp_path))
    tree.find_item("SYS001").review()
    child = tree.find_item("SWR001")
    child.link("SYS001")
    child.clear()
    child.review()
    graph = project_report(tmp_path, tree)
    write(tmp_path / "original.json", graph)
    graph["edges"].clear()
    with pytest.raises(ValueError, match="last parent"):
        propose(tmp_path, graph)


@pytest.mark.usefixtures("baseline")
def test_require_original_rules(tmp_path):
    rules = tmp_path / "rules.json"
    policy = {"risk": [1]}
    write(rules, policy)
    graph = project_report(tmp_path, doorstop.build(root=str(tmp_path)), SCOPE, policy)
    write(tmp_path / "original.json", graph)
    with pytest.raises(ValueError, match="stale"):
        propose(tmp_path, graph)
    preview = exchange(
        tmp_path, tmp_path / "original.json", tmp_path / "edited.json", rules=rules
    )
    assert not preview["changes"]


@pytest.mark.parametrize(
    "metadata", [{"role": "references"}, {"enabled_by": "other/target"}]
)
def test_do_not_count_inapplicable_links(tmp_path, metadata):
    source = tmp_path / "control.txt"
    log = tmp_path / "result.log"
    record = tmp_path / "run.json"
    source.write_text("Check a command.")
    log.write_text("ok")
    write(
        record,
        {
            "scope": SCOPE,
            "exit_code": 0,
            "inputs": {source.name: digest(source)},
            "log": {"path": log.name, "sha256": digest(log)},
            "tests": [{"item": "TST001", "name": "suite::check", "status": "passed"}],
        },
    )
    for prefix in ("SYS", "TST"):
        folder = tmp_path / prefix
        folder.mkdir()
        config = {"prefix": prefix, "digits": 3, "sep": ""}
        if prefix == "TST":
            config["parent"] = "SYS"
        (folder / ".doorstop.yml").write_text(
            yaml.safe_dump({"settings": config, "extensions": {"review_all": True}})
        )
    for uid in ("SYS001", "SYS002", "TST001"):
        artifact = record if uid == "TST001" else source
        assurance = {"scope": SCOPE, "path": artifact.name, "sha256": digest(artifact)}
        data = {"text": uid, "level": int(uid[3:]), "assurance": assurance}
        if uid == "TST001":
            assurance["test"] = "suite::check"
            data["links"] = ["SYS001", "SYS002"]
        if uid == "SYS002":
            data.update({"links": ["SYS001"], "link_attributes": {"SYS001": metadata}})
        (tmp_path / uid[:3] / f"{uid}.yml").write_text(yaml.safe_dump(data))
    tree = doorstop.build(root=str(tmp_path))
    for uid in ("SYS001", "SYS002", "TST001"):
        item = tree.find_item(uid)
        item.clear()
        item.review()
    graph = project_report(tmp_path, tree, SCOPE, test_document="TST")
    assert not graph["graph"]["findings"]
    write(tmp_path / "original.json", graph)
    graph["edges"] = [
        edge
        for edge in graph["edges"]
        if (edge["source"], edge["target"]) != ("TST001", "SYS001")
    ]
    with pytest.raises(ValueError, match="lost test path to SYS001"):
        propose(tmp_path, graph)
