# SPDX-License-Identifier: LGPL-3.0-only

"""Reorder complete existing documents without manipulating item text."""

import json
from pathlib import Path

import pytest
import yaml

import doorstop
from doorstop import outline, settings


@pytest.fixture(name="doc")
def make_document(tmp_path, monkeypatch):
    """Create headings, a normal item and an inactive item."""
    monkeypatch.setattr(settings, "ADDREMOVE_FILES", False)
    tree = doorstop.build(root=str(tmp_path))
    doc = tree.create_document(str(tmp_path / "spec"), "REQ")
    doc.add_item().heading = True
    doc.add_item().text = "Keep this"
    doc.add_item().active = False
    return doc


def snapshot(doc):
    return {item.path: Path(item.path).read_bytes() for item in doc}


def test_export_preview_apply(doc):
    assert outline.current(doc) == [{"REQ001": ["REQ002", "REQ003"]}]
    raw = "- REQ003\n- REQ001:\n  - REQ002\n"
    old = snapshot(doc)
    proposal = outline.reorder(doc, raw)
    assert not proposal["applied"] and snapshot(doc) == old
    assert len(proposal["changes"]) == 3
    outline.reorder(doc, raw, proposal["preview_id"])
    assert outline.current(doc) == yaml.safe_load(raw)
    assert doc.find_item("REQ001").heading
    assert str(doc.find_item("REQ001").level) == "2.0"
    assert doc.find_item("REQ002").text == "Keep this"
    assert not doc.find_item("REQ003", include_inactive=True).active
    assert not outline.reorder(doc, raw)["changes"]


@pytest.mark.parametrize(
    "bad",
    [
        "[]",
        "[REQ001, REQ002]",
        "[REQ001, REQ002, REQ002]",
        "[REQ001, REQ003, TYPO]",
        "[{REQ001: [REQ002], REQ001: [REQ003]}]",
        "[REQ001, {REQ002: []}, REQ003]",
    ],
)
def test_invalid_membership_never_changes_files(doc, bad):
    before = snapshot(doc)
    with pytest.raises(ValueError):
        outline.reorder(doc, bad, "apply")
    assert snapshot(doc) == before


def test_changed_source_rejects_previous_preview(doc):
    sequence = "[REQ003, REQ002, REQ001]"
    proposal = outline.reorder(doc, sequence)
    doc.find_item("REQ002").text = "new wording"
    before = snapshot(doc)
    with pytest.raises(ValueError, match="preview again"):
        outline.reorder(doc, sequence, proposal["preview_id"])
    assert snapshot(doc) == before


def test_cli_full_flow(doc, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["outline", "REQ"])
    outline.main()
    assert yaml.safe_load(capsys.readouterr().out) == outline.current(doc)
    source = tmp_path / "order.yml"
    source.write_text("[REQ002, REQ001, REQ003]")
    args = ["outline", "REQ", str(source)]
    monkeypatch.setattr("sys.argv", args)
    outline.main()
    token = json.loads(capsys.readouterr().out)["preview_id"]
    monkeypatch.setattr("sys.argv", args + ["--apply", token])
    outline.main()
    assert json.loads(capsys.readouterr().out)["applied"]
    assert outline.current(
        doorstop.build(root=str(tmp_path)).document
    ) == yaml.safe_load(source.read_bytes())
