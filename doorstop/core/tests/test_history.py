"""Test actual committed history from item identity and path, including rename."""

import subprocess
import sys

import pytest

from doorstop.assurance import main


def test_history_follows_renames_and_reports_shallow_clone(
    tmp_path, monkeypatch, capfd
):
    root = tmp_path / "original"
    root.mkdir()
    monkeypatch.chdir(root)

    def git(*args):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.name=Example",
                "-c",
                "user.email=example@example.invalid",
                *args,
            ],
            text=True,
        ).strip()

    git("init", "-q")
    (root / ".doorstop.yml").write_text("settings: {prefix: REQ, digits: 3, sep: ''}\n")
    (root / "REQ001.yml").write_text("text: initial\nlevel: 1\n")
    git("add", ".")
    git("commit", "-qm", "Original requirement")
    first = git("rev-parse", "HEAD")
    (root / "moved").mkdir()
    git("mv", "REQ001.yml", "moved/REQ001.yml")
    git("commit", "-qm", "Organize files")
    last = git("rev-parse", "HEAD")
    monkeypatch.setattr(sys, "argv", ["audit", "--history-uid", "req001"])
    assert main() == 0
    output = capfd.readouterr().out
    assert first in output and last in output
    monkeypatch.setattr(sys, "argv", ["audit", "--history", "unknown.yml"])
    with pytest.raises(SystemExit):
        main()
    shallow = tmp_path / "shallow"
    git("clone", "--depth", "1", root.as_uri(), str(shallow))
    monkeypatch.chdir(shallow)
    monkeypatch.setattr(sys, "argv", ["audit", "--history", "moved/REQ001.yml"])
    with pytest.raises(SystemExit):
        main()
    assert "non-shallow" in capfd.readouterr().err
