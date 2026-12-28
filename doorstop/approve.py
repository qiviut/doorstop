# SPDX-License-Identifier: LGPL-3.0-only
"""Record a reviewer's decision for one reviewed, current item."""

import argparse
import json
from datetime import date
from pathlib import Path

import doorstop
from doorstop.core.approvals import approve


def main():
    """Append one decision on the current revision without refreshing any stamps."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("uid")
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--role", required=True)
    parser.add_argument("--date", "--day", default=date.today().isoformat())
    parser.add_argument("--minutes", type=int, required=True)
    args = parser.parse_args()
    try:
        tree = doorstop.build(root=str(Path.cwd()))
        record = approve(
            tree.find_item(args.uid), args.reviewer, args.role, args.date, args.minutes
        )
    except (doorstop.DoorstopError, OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(record, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
