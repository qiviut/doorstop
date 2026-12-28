# SPDX-License-Identifier: LGPL-3.0-only

"""Exercise issued UID retention with real files and legacy migrations."""

import json
import subprocess
from pathlib import Path

import pytest
import yaml

import doorstop
from doorstop import identities, settings
from doorstop.core import importer
from doorstop.core.identities import FILENAME, IdentityError, initialize, issues


@pytest.fixture(autouse=True)
def no_staging(monkeypatch):
    """Keep test-only files outside version control unless explicitly added."""
    monkeypatch.setattr(settings, "ADDREMOVE_FILES", False)


def build(root):
    """Reload the project without any preexisting cache."""
    return doorstop.build(root=str(root))


def create(root, **kwargs):
    """Create a managed project via the same entry point as doorstop create."""
    return build(root).create_document(str(root / "spec"), "REQ", **kwargs)


def test_retirement_and_explicit_aliases(tmp_path):
    document = create(tmp_path, sep="-")
    one = document.add_item()
    named = document.add_item(name="HEAT")
    one.delete()
    document.remove_item(named.uid)
    project = build(tmp_path)
    spec = project.document
    assert str(spec.add_item().uid) == "REQ-002"
    assert str(tmp_path / FILENAME) in spec.config_sources
    with pytest.raises(IdentityError, match="already issued"):
        spec.add_item(number=1)
    with pytest.raises(IdentityError, match="already issued"):
        spec.add_item(name="HEAT")
    with pytest.raises(IdentityError, match="already issued"):
        importer.add_item("REQ", "req1", document=spec)
    assert not list(issues(project))
    assert not (tmp_path / (FILENAME + ".lock")).exists()


def test_previous_document_identity_survives_deletion(tmp_path):
    document = create(tmp_path)
    document.add_item()
    document.delete()
    Path(document.config).unlink(missing_ok=True)
    revived = create(tmp_path)
    assert str(revived.add_item().uid) == "REQ002"


def test_disjoint_prefixes_and_inactive_items(tmp_path):
    doc = create(tmp_path)
    leaf = doc.tree.create_document(str(tmp_path / "test"), "TST", parent="REQ")
    doc.add_item(number=91).active = False
    assert str(leaf.add_item().uid) == "TST001"
    assert str(build(tmp_path).document.add_item().uid) == "REQ092"
    assert not list(issues(build(tmp_path)))


def test_concurrent_allocator_cannot_claim_same_id(tmp_path):
    create(tmp_path)
    old = build(tmp_path).document
    number = old.next_number
    current = build(tmp_path).document
    current.add_item().text = "first"
    with pytest.raises(IdentityError, match="already issued"):
        old.add_item(name=str(number))
    assert build(tmp_path).find_item("REQ001").text == "first"
    assert str(old.add_item().uid) == "REQ002"


@pytest.mark.parametrize("ext", ["csv", "yml"])
def test_bulk_update_preserves_uid_then_rejects_reuse(tmp_path, ext):
    doc = create(tmp_path)
    item = doc.add_item()
    item.set("custom", "preserve")
    content = {"csv": "uid,text\nREQ001,updated\n", "yml": "REQ001:\n  text: updated\n"}
    source = tmp_path / f"replacement.{ext}"
    source.write_text(content[ext])
    old = (tmp_path / FILENAME).read_bytes()
    importer.import_file(str(source), doc)
    assert item.text == "updated" and item.get("custom") == "preserve"
    assert (tmp_path / FILENAME).read_bytes() == old
    item.delete()
    with pytest.raises(IdentityError, match="already issued"):
        importer.import_file(str(source), doc)
    assert not Path(item.path).exists()


def test_unmanaged_project_and_migration(tmp_path, monkeypatch):
    config = tmp_path / ".doorstop.yml"
    config.write_text("settings:\n  prefix: REQ\n")
    (tmp_path / "REQ001.yml").write_text("level: 1\ntext: hello\n")
    tree = build(tmp_path)
    ledger = tmp_path / FILENAME
    assert not list(issues(tree)) and tree.document.next_number == 2
    assert not ledger.exists()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["ids", "init"])
    assert identities.main() == 0
    assert json.loads(ledger.read_bytes())["live"] == ["REQ001"]
    with pytest.raises(IdentityError, match="already exists"):
        initialize(tree)
    monkeypatch.setattr("sys.argv", ["ids", "check"])
    assert identities.main() == 0
    tree.find_item("REQ001").delete()
    assert build(tmp_path).document.next_number == 2


def test_migration_with_git_history(tmp_path):
    def git(*args):
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.org",
                *args,
            ],
            cwd=tmp_path,
            check=True,
        )

    git("init", "-q")
    (tmp_path / ".doorstop.yml").write_text("settings:\n  prefix: REQ\n")
    old = tmp_path / "REQ054.yml"
    old.write_text("text: legacy\n")
    git("add", ".")
    git("commit", "-qm", "first")
    old.unlink()
    git("commit", "-qam", "retire")
    project = build(tmp_path)
    initialize(project, from_git=True)
    assert project.document.next_number == 55
    with pytest.raises(IdentityError):
        project.document.add_item(name="54")


def test_registry_detects_external_changes(tmp_path):
    item = create(tmp_path).add_item()
    path = Path(item.path)
    content = path.read_bytes()
    path.unlink()
    assert "registered item missing" in str(next(issues(build(tmp_path))))
    path.write_bytes(content)
    item.delete()
    path.write_bytes(content)
    assert "retired UID reused" in str(next(issues(build(tmp_path))))
    assert "retired UID reused" in str(next(build(tmp_path).get_issues()))


@pytest.mark.parametrize(
    "broken",
    [
        "",
        "{}",
        '{"version":1,"live":["REQ001","req1"],"retired":[]}',
        '{"version":1,"live":[],"retired":[],"retired":[]}',
    ],
)
def test_corrupt_registry_fails_closed(tmp_path, broken):
    doc = create(tmp_path)
    item = doc.add_item()
    ledger = tmp_path / FILENAME
    ledger.write_text(broken)
    with pytest.raises(IdentityError, match="invalid"):
        doc.add_item()
    with pytest.raises(IdentityError, match="invalid"):
        item.delete()
    assert Path(item.path).exists()
    assert ledger.read_text() == broken
    assert not (tmp_path / (FILENAME + ".lock")).exists()


def test_missing_required_ledger_and_lock_contention(tmp_path):
    doc = create(tmp_path)
    lock = tmp_path / (FILENAME + ".lock")
    lock.write_text("busy")
    with pytest.raises(IdentityError, match="cannot lock"):
        doc.add_item()
    assert lock.read_text() == "busy"
    lock.unlink()
    (tmp_path / FILENAME).unlink()
    with pytest.raises(IdentityError, match="missing"):
        build(tmp_path).document.add_item()


def test_document_settings_keep_extensions_and_publish(tmp_path):
    doc = create(tmp_path)
    config = Path(doc.config)
    raw = yaml.safe_load(config.read_bytes())
    raw["extensions"]["review_all"] = True
    raw["attributes"] = {"publish": ["rationale"]}
    config.write_text(yaml.safe_dump(raw))
    doc = build(tmp_path).document
    doc.digits = 5
    updated = yaml.safe_load(config.read_bytes())
    assert updated["attributes"] == raw["attributes"]
    assert updated["extensions"] == raw["extensions"]


@pytest.mark.parametrize(
    "extensions",
    [
        b"",
        b"extensions: {review_all: true} # inline\r\n",
        b"extensions:\r\n  # Other extension\r\n  review_all: true\r\n",
    ],
)
def test_migration_preserves_includes_and_refuses_missing_ledger(tmp_path, extensions):
    config = tmp_path / ".doorstop.yml"
    original = (
        b"# Keep this comment\r\nsettings: {prefix: REQ}\r\n"
        b"attributes: !include rules.yml\r\n"
    )
    config.write_bytes(original + extensions)
    rules = tmp_path / "rules.yml"
    rules.write_bytes(b"reviewed: [rationale]\n")
    initialize(build(tmp_path))
    assert original in config.read_bytes().replace(
        b"extensions: {uid_registry: true}\r\n", b""
    )
    assert rules.read_bytes() == b"reviewed: [rationale]\n"
    assert b"uid_registry: true" in config.read_bytes()
    (tmp_path / FILENAME).unlink()
    with pytest.raises(IdentityError, match="missing"):
        build(tmp_path).document.add_item()


def test_cannot_rewrite_external_extensions(tmp_path):
    config = tmp_path / ".doorstop.yml"
    old = "settings: {prefix: REQ}\nextensions: !include shared.yml\n"
    config.write_text(old)
    (tmp_path / "shared.yml").write_text("review_all: true\n")
    with pytest.raises(IdentityError, match="local mapping"):
        initialize(build(tmp_path))
    assert config.read_text() == old
    assert not (tmp_path / FILENAME).exists()
