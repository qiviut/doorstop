# SPDX-License-Identifier: LGPL-3.0-only

"""Read Git provenance for publications without switching working revisions."""

import re
import subprocess

from doorstop.common import DoorstopError


def read_git(root, *args):
    """Read Git output at the selected project, ignoring replacement objects."""
    try:
        return subprocess.check_output(
            ["git", "--no-optional-locks", "--no-replace-objects", *args],
            cwd=root,
            stderr=subprocess.PIPE,
        ).decode("utf-8", errors="backslashreplace")
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode("utf-8", errors="replace").strip()
        raise DoorstopError(f"Git {args[0]} failed in {root}: {detail}") from exc
    except OSError as exc:
        raise DoorstopError(f"Cannot run Git in {root}: {exc}") from exc


def require_commit(root, revision):
    """Require the complete object name of a commit using this repo's hash format."""
    if (
        not re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", revision)
        or read_git(root, "rev-parse", "--verify", revision).strip() != revision
        or read_git(root, "cat-file", "-t", revision).strip() != "commit"
    ):
        raise DoorstopError(f"Expected a full Git commit ID, got {revision!r}")
    return revision


def git_revision(root):
    """Identify HEAD and flag unstaged, staged or untracked changes before writing."""
    if not root:
        raise DoorstopError("Git provenance needs a project root")
    commit = read_git(root, "rev-parse", "--verify", "HEAD^{commit}").strip()
    status = read_git(
        root,
        "status",
        "--porcelain",
        "--untracked-files=normal",
        "--ignore-submodules=none",
    )
    suffix = " (uncommitted changes)" if status else ""
    return f"Git HEAD {commit}{suffix}"
