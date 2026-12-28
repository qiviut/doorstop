# SPDX-License-Identifier: LGPL-3.0-only

"""Check that exporting or editing a graph cannot silently redefine a baseline."""

import json
from copy import deepcopy

import pytest

from doorstop.assurance import changes, main, report
from doorstop.core.tests.test_assurance import project


@pytest.fixture(name="snapshot")
def graph_snapshot(tmp_path):
    first, second, child = project(tmp_path)
    for parent in (first, second):
        parent.review()
        child.link(parent.uid)
    child.clear()
    child.review()
    return report(tmp_path, [first, second, child], "build/target", {"risk": [1]})


def test_reordered_graph_is_equivalent(snapshot):
    reordered = json.loads(json.dumps(snapshot, sort_keys=True))
    reordered["nodes"].reverse()
    reordered["edges"].reverse()
    assert not list(changes(reordered, snapshot))


@pytest.mark.parametrize("field", ["directed", "multigraph"])
def test_graph_flags_are_type_sensitive(snapshot, field):
    edited = deepcopy(snapshot)
    edited[field] = int(edited[field])
    assert list(changes(edited, snapshot)) == ["graph structure changed"]


@pytest.mark.parametrize(
    ("field", "value"),
    [("text", "Different requirement"), ("reviewed", 1), ("active", 1.0)],
)
def test_transformed_node_detected_without_file_drift(snapshot, field, value):
    edited = deepcopy(snapshot)
    edited["nodes"][0][field] = value
    assert list(changes(edited, snapshot)) == ["REQ001: exported attributes changed"]


def test_nested_artifact_metadata_is_compared(snapshot):
    edited = deepcopy(snapshot)
    edited["nodes"][0]["artifact"]["sha256"] = "0" * 64
    assert list(changes(edited, snapshot)) == ["REQ001: exported attributes changed"]


def test_file_change_has_one_finding(snapshot):
    edited = deepcopy(snapshot)
    edited["nodes"][0].update(text="New text", sha256="0" * 64)
    assert list(changes(snapshot, edited)) == ["REQ001: changed"]


@pytest.mark.parametrize(
    ("field", "value"), [("suspect", 0), ("suspect", True), ("label", "other")]
)
def test_edited_relation(snapshot, field, value):
    edited = deepcopy(snapshot)
    edited["edges"][0][field] = value
    assert list(changes(edited, snapshot)) == ["REQ003 -> REQ001: link changed"]


def test_reversed_relation(snapshot):
    edited = deepcopy(snapshot)
    edited["edges"][0].update(source="REQ001", target="REQ003")
    assert list(changes(snapshot, edited)) == [
        "REQ001 -> REQ003: link added",
        "REQ003 -> REQ001: link removed",
    ]


@pytest.mark.parametrize("collection", ["nodes", "edges"])
def test_repeated_identity_rejected(snapshot, collection):
    edited = deepcopy(snapshot)
    edited[collection].append(edited[collection][0])
    with pytest.raises(ValueError, match="duplicate"):
        list(changes(edited, snapshot))


def test_export_with_missing_link_fails_cli(snapshot, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    args = ["audit", "--scope", snapshot["graph"]["scope"]]
    monkeypatch.setattr("sys.argv", args)
    assert main() == 0
    edited = json.loads(capsys.readouterr().out)
    edited["edges"].pop()
    path = tmp_path / "edited.json"
    path.write_text(json.dumps(edited))
    monkeypatch.setattr("sys.argv", args + ["--baseline", str(path)])
    assert main() == 1
    assert json.loads(capsys.readouterr().out)["graph"]["findings"] == [
        "REQ003 -> REQ002: link added"
    ]


def test_missing_test_document_is_only_equivalent_to_null(snapshot):
    old = deepcopy(snapshot)
    old["graph"].pop("test_document", None)
    snapshot["graph"]["test_document"] = None
    assert not list(changes(old, snapshot))
    snapshot["graph"]["test_document"] = "TST"
    assert list(changes(old, snapshot)) == ["test document changed"]
    old["graph"]["test_document"] = "OTHER"
    assert list(changes(old, snapshot)) == ["test document changed"]


def test_additional_node_and_edge_fields_are_preserved(snapshot):
    snapshot["nodes"][0]["extra"] = {"role": "requirement", "facts": ["a", 3]}
    snapshot["edges"][0]["extra"] = "authored"
    roundtrip = json.loads(json.dumps(snapshot, sort_keys=True))
    assert not list(changes(roundtrip, snapshot))
    del roundtrip["nodes"][0]["extra"]
    del roundtrip["edges"][0]["extra"]
    assert list(changes(roundtrip, snapshot)) == [
        "REQ001: exported attributes changed",
        "REQ003 -> REQ001: link changed",
    ]


def test_dangling_endpoint_rejected(snapshot):
    edited = deepcopy(snapshot)
    edited["edges"][0]["source"] = "NO-SUCH-ID"
    with pytest.raises(ValueError, match="endpoint"):
        list(changes(edited, snapshot))


def test_duplicate_baseline_key_fails_cli(snapshot, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "duplicate.json"
    path.write_text('{"edges": [], ' + json.dumps(snapshot)[1:])
    args = ["audit", "--scope", snapshot["graph"]["scope"], "--baseline", str(path)]
    monkeypatch.setattr("sys.argv", args)
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert "invalid baseline: duplicate key" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [
        ["--test-document", "TST"],
        ["--scope", "build/target", "--test-document", " "],
        ["--test-document", "TST", "--history", "REQ001.yml"],
    ],
)
def test_test_document_cli_errors(monkeypatch, args):
    monkeypatch.setattr("sys.argv", ["audit", *args])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
