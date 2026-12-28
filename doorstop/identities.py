# SPDX-License-Identifier: LGPL-3.0-only

"""Initialize or verify the project's allocation ledger from the project root."""

import argparse
import subprocess
import sys
from pathlib import Path

import doorstop
from doorstop.core.identities import FILENAME, initialize, issues


def main():
    """Never rebuild or replace an existing ledger."""
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    init = actions.add_parser("init", help="migrate a legacy project")
    init.add_argument("--from-git", action="store_true", help="retire historical IDs")
    actions.add_parser("check", help="verify all registered items")
    args = parser.parse_args()
    root = Path.cwd()
    try:
        tree = doorstop.build(root=str(root))
        if not tree.document:
            parser.error("no Doorstop documents in this project")
        if args.action == "init":
            if tree.document.extensions.get("uid_registry") is True:
                parser.error("project already managed, restore the original ledger")
            print(initialize(tree, from_git=args.from_git))
        if not (root / FILENAME).is_file():
            parser.error("project has no identity ledger")
        findings = list(issues(tree))
        for finding in findings:
            print(finding, file=sys.stderr)
        return int(bool(findings))
    except (doorstop.DoorstopError, OSError, subprocess.CalledProcessError) as exc:
        return parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
