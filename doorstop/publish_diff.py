# SPDX-License-Identifier: LGPL-3.0-only

"""Publish a standalone HTML difference report between two full Git commit IDs."""

import argparse
from html import escape
from pathlib import Path

from doorstop.common import DoorstopError
from doorstop.core.publication import read_git, require_commit

# Keep the file inventory and patch on the same rename and content settings.
_OPTIONS = (
    "--find-renames",
    "--no-relative",
    "--ignore-submodules=none",
    "--no-ext-diff",
    "--no-textconv",
    "--no-color",
)
_STYLES = """
body { max-width: 78rem; margin: auto; padding: 1rem; color: #18303b;
       font: 1rem/1.45 system-ui, sans-serif; }
code, pre { overflow-wrap: anywhere; white-space: pre-wrap; }
table { border-collapse: collapse; width: 100%; }
td, th { text-align: left; padding: .5rem; border: 1px solid #bbc7cb; }
th { background: #edf3f5; }
pre { border: 1px solid #bbc7cb; padding: .75rem; }
.add { color: #0e5328; background: #dff7e4; }
.del { color: #851b15; background: #ffe5e2; }
.file { font-weight: bold; }
.hunk { color: #274e8b; }
"""


def _path(fields):
    """Read a filename from the inventory, rejecting incomplete output."""
    name = next(fields, "")
    if not name:
        raise DoorstopError("Incomplete Git diff inventory")
    return escape(name)


def _inventory(output):
    """Parse NUL-delimited names so paths cannot introduce artificial rows."""
    fields = iter(output.rstrip("\0").split("\0") if output else ())
    labels = {"A": "Added", "D": "Deleted", "M": "Modified", "T": "Type changed"}
    for status in fields:
        label = labels.get(status, status)
        path = _path(fields)
        if status.startswith("R"):
            label = "Renamed"
            path += " → " + _path(fields)
        yield f"<tr><td>{escape(label)}</td><td><code>{path}</code></td></tr>"


def _patch(output):
    """Annotate escaped patch lines without interpreting any repository markup."""
    styles = {"-": "del", "+": "add", "@": "hunk", "d": "file"}
    for line in output.split("\n"):
        style = styles.get(line[:1], "context")
        yield f'<span class="{style}">{escape(line)}</span>'


def report(root, base, head):
    """Compare committed snapshots, even when the working tree has local edits."""
    revisions = (require_commit(root, base), require_commit(root, head), "--")
    inventory = read_git(root, "diff", *_OPTIONS, "--name-status", "-z", *revisions)
    patch = read_git(root, "diff", *_OPTIONS, "--full-index", *revisions)
    rows = list(_inventory(inventory))
    changes = "\n".join(_patch(patch))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Doorstop change report</title><style>{_STYLES}</style></head>
<body><h1>Doorstop change report</h1>
<p>From <code>{base}</code><br>To <code>{head}</code></p>
<h2>Changed files ({len(rows)})</h2>
<table><thead><tr><th>Change</th><th>Repository path</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<h2>Git patch</h2><pre>{changes if patch else 'No differences.'}</pre>
</body></html>
"""


def main():
    """Publish a report for the repository containing the working directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="earlier full commit ID")
    parser.add_argument("head", help="later full commit ID")
    parser.add_argument("output", type=Path, help="HTML report path")
    args = parser.parse_args()
    try:
        html = report(Path.cwd(), args.base, args.head)
        args.output.write_text(html, encoding="utf-8")
    except (DoorstopError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
