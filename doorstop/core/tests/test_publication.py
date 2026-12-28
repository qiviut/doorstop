# SPDX-License-Identifier: LGPL-3.0-only

"""Exercise source-aware publishing with Git and real item files."""

import subprocess
import sys
from pathlib import Path

import pytest

import doorstop
from doorstop import publish_diff
from doorstop.common import DoorstopError
from doorstop.core import publisher
from doorstop.core.publication import git_revision, require_commit
from doorstop.core.publishers.latex import LaTeXPublisher


def git(repo, *args):
    return subprocess.check_output(
        [
            "git",
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "-c",
            "commit.gpgSign=false",
            *args,
        ],
        cwd=repo,
        text=True,
    ).strip()


def commit(repo):
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Example change")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture(name="project")
def source_project(tmp_path, monkeypatch):
    """Each level has a selected link but no quote should expand recursively."""
    monkeypatch.setattr(doorstop.settings, "ADDREMOVE_FILES", False)
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    for prefix, parent in [("REQ", None), ("SWR", "REQ"), ("TST", "SWR")]:
        doc = root / prefix
        doc.mkdir()
        config = f"settings:\n  prefix: {prefix}\n  sep: ''\n  digits: 3\n"
        if parent:
            config += f"  parent: {parent}\n"
        (doc / ".doorstop.yml").write_text(config, encoding="utf-8")
        (doc / f"{prefix}001.yml").write_text(
            f"level: 1\ntext: Statement in {prefix}\n", encoding="utf-8"
        )
    tree = doorstop.build(root=str(root))
    req, swr, tst = [tree.find_item(prefix + "001") for prefix in ("REQ", "SWR", "TST")]
    swr.text = "Hold <low> & 50%\nSecond_line " + r"\input{bad}"
    for consumer, source in [(swr, req), (tst, swr)]:
        consumer.link(source.uid)
        consumer.set(
            "link_attributes", {str(source.uid).lower(): {"include_text": True}}
        )
        consumer.clear()
        consumer.review()
    head = commit(root)
    return root, head, doorstop.build(root=str(root))


@pytest.mark.parametrize(
    ("ext", "filename", "also"),
    [
        (".txt", "TST.txt", []),
        (".md", "TST.md", ["index.md"]),
        (
            ".html",
            "documents/TST.html",
            ["index.html", "traceability.html", "traceability.csv"],
        ),
        (".tex", "TST.tex", ["traceability.tex"]),
    ],
)
def test_publications_quote_only_selected_current_parents(
    project, tmp_path, ext, filename, also
):
    root, head, tree = project
    out = tmp_path / "release"
    publisher.publish(
        tree, str(out), ext, index=True, git_hash=True, include_linked_text=True
    )
    for name in [filename, *also]:
        output = (out / name).read_text(encoding="utf-8")
        assert f"Git HEAD {head}" in output
        assert "uncommitted changes" not in output
    output = (out / filename).read_text(encoding="utf-8")
    assert "Source SWR001" in output
    assert "Statement in REQ" not in output
    if ext in (".md", ".html"):
        assert "Hold &lt;low&gt; &amp; 50%" in output and "<low>" not in output
    elif ext == ".tex":
        assert r"Second\_line \textbackslash{}input\{bad\}" in output
        assert r"\input{bad}" not in output
    else:
        assert "Hold <low> & 50%" in output
    assert git(root, "status", "--porcelain") == ""


def test_publication_requires_explicit_selection(project):
    _, _, tree = project
    test = tree.find_item("TST001")
    assert "Source SWR001" not in "\n".join(publisher.publish_lines(test))
    test.set("link_attributes", {"SWR001": {"include_text": False}})
    lines = publisher.publish_lines(test, include_linked_text=True)
    assert "Source SWR001" not in "\n".join(lines)


@pytest.mark.parametrize(
    "fault", ["stale", "missing", "orphan", "invalid", "empty", "inactive"]
)
def test_bad_quote_leaves_previous_report_intact(project, tmp_path, fault):
    root, _, tree = project
    swr, test = tree.find_item("SWR001"), tree.find_item("TST001")
    if fault == "stale":
        swr.text = "Changed"
    elif fault == "missing":
        Path(swr.path).unlink()
    elif fault == "inactive":
        swr.active = False
    elif fault == "orphan":
        test.set("link_attributes", {"SWR009": {"include_text": True}})
    elif fault == "invalid":
        test.set("link_attributes", {"SWR001": {"include_text": "yes"}})
    else:
        swr.text = ""
        test.clear()
    doc = doorstop.build(root=str(root)).find_document("TST")
    target = tmp_path / "result.txt"
    target.write_text("Previous release", encoding="utf-8")
    with pytest.raises(DoorstopError):
        publisher.publish(doc, str(target), include_linked_text=True)
    assert target.read_text(encoding="utf-8") == "Previous release"


def test_publish_cli_stdout_and_stale_error(project):
    root, head, tree = project
    cmd = [
        sys.executable,
        "-m",
        "doorstop.cli.main",
        "publish",
        "TST",
        "--html",
        "--git-hash",
        "--include-linked-text",
    ]
    report = subprocess.check_output(cmd, cwd=root, text=True)
    assert report.startswith("<!DOCTYPE html>") and head in report
    assert "Source SWR001" in report
    tree.find_item("SWR001").text = "Change"
    failed = subprocess.run(cmd, cwd=root, capture_output=True, check=False, text=True)
    assert failed.returncode == 1 and not failed.stdout
    assert "suspect parent" in failed.stderr


def test_provenance_requires_git_commit(tmp_path):
    git(tmp_path, "init", "-q")
    with pytest.raises(DoorstopError, match="Git rev-parse failed"):
        git_revision(tmp_path)


@pytest.mark.parametrize("object_format", ["sha1", "sha256"])
def test_immutable_diff_and_dirty_status(tmp_path, object_format):
    git(tmp_path, "init", "-q", f"--object-format={object_format}")
    (tmp_path / "before.yml").write_text("original")
    (tmp_path / "removed.txt").write_text("remove")
    (tmp_path / "edit.yml").write_text("old")
    base = commit(tmp_path)
    (tmp_path / "before.yml").rename(tmp_path / "after.yml")
    (tmp_path / "removed.txt").unlink()
    (tmp_path / "edit.yml").write_text("new")
    (tmp_path / "extra.txt").write_text("<span>Review this</span>")
    head = commit(tmp_path)
    git(tmp_path, "tag", "-a", "-m", "fixture", "annotated")
    tag = git(tmp_path, "rev-parse", "annotated")
    blob = git(tmp_path, "rev-parse", "HEAD:edit.yml")
    (tmp_path / "edit.yml").write_text("unstaged change")
    assert git_revision(tmp_path) == f"Git HEAD {head} (uncommitted changes)"
    html = publish_diff.report(tmp_path, base, head)
    assert base in html and head in html
    assert "unstaged change" not in html
    assert "&lt;span&gt;Review this&lt;/span&gt;" in html
    assert "before.yml → after.yml" in html
    for change in ["Added", "Deleted", "Renamed", "Modified"]:
        assert change in html
    for revision in ["HEAD", head[:8], "annotated", tag, blob, head[:-1]]:
        with pytest.raises(DoorstopError):
            require_commit(tmp_path, revision)
    if object_format == "sha256":
        with pytest.raises(DoorstopError):
            require_commit(tmp_path, head[:40])
    assert git(tmp_path, "rev-parse", "HEAD") == head


def test_diff_cli_in_subdirectory_preserves_all_paths(project, tmp_path, monkeypatch):
    root, base, _ = project
    (root / "REQ/REQ001.yml").write_text("text: Added detail\n", encoding="utf-8")
    head = commit(root)
    git(root, "config", "diff.relative", "true")
    monkeypatch.chdir(root / "TST")
    output = tmp_path / "change.html"
    argv = ["publish_diff", base, head, str(output)]
    monkeypatch.setattr(sys, "argv", argv)
    publish_diff.main()
    html = output.read_text(encoding="utf-8")
    assert "REQ/REQ001.yml" in html and "Added detail" in html
    argv[2] = "HEAD"
    with pytest.raises(SystemExit) as exc:
        publish_diff.main()
    assert exc.value.code == 2
    assert output.read_text(encoding="utf-8") == html


def test_untracked_and_staged_work_is_labelled(project):
    root, head, _ = project
    (root / "new.txt").write_text("Local data", encoding="utf-8")
    expected = f"Git HEAD {head} (uncommitted changes)"
    assert git_revision(root) == expected
    git(root, "add", "new.txt")
    assert git_revision(root) == expected


@pytest.mark.parametrize("empty", [False, True])
def test_latex_matrix_uses_document_headers_and_keeps_first_path(
    project, tmp_path, monkeypatch, empty
):
    _, _, tree = project
    if empty:
        monkeypatch.setattr(tree, "get_traceability", lambda full: [])
    LaTeXPublisher(tree, ".tex").create_matrix(tmp_path)
    matrix = (tmp_path / "traceability.tex").read_text(encoding="utf-8")
    headers = r"\textbf{REQ} & \textbf{SWR} & \textbf{TST}\\"
    assert matrix.count(headers) == 2
    assert "None" not in matrix
    cells = " & ".join(
        rf"\hyperref[{uid}]{{{uid}}}" for uid in ["REQ001", "SWR001", "TST001"]
    )
    assert matrix.count(cells) == (0 if empty else 1)
