# SPDX-License-Identifier: LGPL-3.0-only
"""Approval writers must retain history and detect stale project state."""

import json
from pathlib import Path

import pytest

import doorstop
from doorstop import settings
from doorstop.approve import main
from doorstop.core import approvals
from doorstop.core.tests.test_assurance import project
from doorstop.core.vcs.base import BaseWorkingCopy


def _load(root):
    return doorstop.build(root=str(root)).find_item("REQ001")


def _approve(item, reviewer="One"):
    return approvals.approve(item, reviewer, "quality", "2025-02-21", 10)


def test_cached_approvals_merge_and_refresh_without_staging(tmp_path, monkeypatch):
    item = project(tmp_path)[0]
    item.review()
    other = _load(tmp_path)
    assert other.reviewed
    monkeypatch.setattr(settings, "ADDREMOVE_FILES", True)
    monkeypatch.setattr(
        BaseWorkingCopy, "mark_edited", lambda *_: pytest.fail("staged")
    )
    first = _approve(item)
    with pytest.raises(ValueError, match="already"):
        _approve(other)
    second = _approve(other, "Two")
    third = _approve(item, "Three")
    fourth = _approve(item, "Four")
    assert item.get("approvals") == [first, second, third, fourth]
    assert _load(tmp_path).get("approvals") == item.get("approvals")


@pytest.mark.parametrize("change", ["edited", "reviewed", "unsaved", "history"])
def test_stale_cache_cannot_replace_another_edit(tmp_path, change):
    item = project(tmp_path)[0]
    item.review()
    _approve(item)
    other = _load(tmp_path)
    if change == "history":
        other.set("approvals", [])
    elif change == "unsaved":
        item.auto = False
        item.text = "Unsaved local change"
    else:
        other.text = "External change"
        if change == "reviewed":
            other.review()
    path = Path(item.path)
    expected = path.read_bytes()
    with pytest.raises(ValueError, match="stale|history changed"):
        _approve(item, "Two")
    assert path.read_bytes() == expected
    assert len(item.get("approvals")) == 1


def test_stale_parent_is_not_cleared_by_approval(tmp_path):
    parent, child, _ = project(tmp_path)
    parent.review()
    child.link(parent.uid)
    child.clear()
    child.review()
    original = Path(child.path).read_bytes()
    _load(tmp_path).text = "Parent changed in another tree"
    assert child.cleared
    with pytest.raises(ValueError, match="parent|suspect"):
        _approve(child)
    assert Path(child.path).read_bytes() == original


def test_stale_included_settings(tmp_path):
    project(tmp_path)
    (tmp_path / ".doorstop.yml").write_text(
        "settings: {prefix: REQ}\nattributes: !include shared/attrs.yml\n"
    )
    (tmp_path / "shared").mkdir()
    (tmp_path / "shared" / "attrs.yml").write_text(
        "defaults: !include ../defaults.yml\n"
    )
    defaults = tmp_path / "defaults.yml"
    defaults.write_text("scope: test\n")
    item = _load(tmp_path)
    item.review()
    _approve(item)
    original = Path(item.path).read_bytes()
    defaults.write_text("scope: production\n")
    with pytest.raises(ValueError, match="configuration"):
        _approve(item, "Two")
    assert Path(item.path).read_bytes() == original


def test_reject_decision_that_would_invalidate_legacy_review(tmp_path):
    project(tmp_path)
    (tmp_path / ".doorstop.yml").write_text(
        "settings: {prefix: REQ}\nattributes: {reviewed: [approvals]}\n"
    )
    item = _load(tmp_path)
    item.review()
    original = Path(item.path).read_bytes()
    with pytest.raises(ValueError, match="would change"):
        _approve(item)
    assert Path(item.path).read_bytes() == original
    assert item.reviewed and item.get("approvals") is None


def test_legacy_true_is_not_an_explicit_review(tmp_path):
    item = project(tmp_path)[0]
    item.reviewed = True
    path = Path(item.path)
    original = path.read_bytes()
    assert item.reviewed  # This legacy getter updates only the cached stamp.
    with pytest.raises(ValueError, match="review the item"):
        _approve(item)
    assert path.read_bytes() == original


@pytest.mark.parametrize("changed", ["REQ001.yml", "REQ002.yml", ".doorstop.yml"])
def test_late_edits_are_not_overwritten(tmp_path, monkeypatch, changed):
    item, parent, _ = project(tmp_path)
    item.link(parent.uid)
    item.clear()
    item.review()
    target = Path(item.path)
    expected = target.read_bytes()
    path = tmp_path / changed
    external = path.read_bytes() + b"# Concurrent edit\n"
    render = approvals._updated_item  # pylint: disable=protected-access

    def race(*args):
        result = render(*args)
        path.write_bytes(external)
        return result

    monkeypatch.setattr(approvals, "_updated_item", race)
    with pytest.raises(ValueError, match="concurrent change"):
        _approve(item)
    assert path.read_bytes() == external
    assert target.read_bytes() == (external if target == path else expected)
    assert item.get("approvals") is None
    assert not list(tmp_path.glob(".ds-stage-*"))


def test_busy_and_failed_writes_leave_no_partial_decision(tmp_path, monkeypatch):
    item = project(tmp_path)[0]
    item.review()
    original = Path(item.path).read_bytes()
    lock = tmp_path / ".doorstop-approve.lock"
    lock.touch()
    with pytest.raises(ValueError, match="in progress"):
        _approve(item)
    lock.unlink()

    def fail(*_):
        raise OSError("write failed")

    monkeypatch.setattr("doorstop.core.transactions.os.replace", fail)
    with pytest.raises(OSError, match="write failed"):
        _approve(item)
    assert not lock.exists()
    assert not list(tmp_path.glob(".ds-stage-*"))
    assert Path(item.path).read_bytes() == original
    assert item.get("approvals") is None


def test_cli_preserves_markdown_and_explicit_day(tmp_path, monkeypatch, capsys):
    (tmp_path / ".doorstop.yml").write_text(
        "settings: {prefix: REQ, itemformat: markdown}\n"
    )
    (tmp_path / "REQ001.md").write_text("---\nlevel: 1\n---\n# Title\n\nText\n")
    item = _load(tmp_path)
    item.review()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "sys.argv",
        [
            "approve",
            "REQ001",
            "--role",
            "test",
            "--reviewer",
            "One",
            "--minutes",
            "5",
            "--day",
            "2025-01-04",
        ],
    )
    assert main() == 0
    record = json.loads(capsys.readouterr().out)
    assert record["date"] == "2025-01-04"
    current = _load(tmp_path)
    assert current.get("approvals") == [record]
    assert current.reviewed and approvals.revision(current) == approvals.revision(item)
