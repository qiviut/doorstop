# SPDX-License-Identifier: LGPL-3.0-only
"""Measure real YAML loading, validation, auditing and Markdown publication."""

import argparse
import json
import platform
import tempfile
from pathlib import Path
from time import perf_counter

import doorstop
from doorstop import settings
from doorstop.assurance import project_report
from doorstop.core.publisher import publish
from doorstop.core.types import Stamp


def generate(root, count):
    """Build one requirement and a distinct verifying child for each pair."""
    for prefix in ("REQ", "TST"):
        folder = root / prefix
        folder.mkdir()
        (folder / ".doorstop.yml").write_text(
            f"settings:\n  prefix: {prefix}\n  digits: 6\n  sep: ''\n"
            + ("  parent: REQ\n" if prefix == "TST" else ""),
            encoding="utf-8",
        )
    for i in range(1, count + 1):
        uid, test = f"REQ{i:06}", f"TST{i:06}"
        parent, child = f"Requirement for channel {i}", f"Verify channel {i}"
        stamp = Stamp(uid, parent, "")
        (root / "REQ" / f"{uid}.yml").write_text(
            f"level: {i}\ntext: {parent}\nreviewed: {stamp}\n", encoding="utf-8"
        )
        (root / "TST" / f"{test}.yml").write_text(
            f"level: {i}\ntext: {child}\nreviewed: {Stamp(test, child, '', uid)}\n"
            f"links:\n- {uid}: {stamp}\n",
            encoding="utf-8",
        )


def measure(root, pairs):
    """Time the cold item load and the following operations on the loaded tree."""
    settings.REFORMAT = settings.ADDREMOVE_FILES = settings.REVIEW_NEW_ITEMS = False
    settings.STAMP_NEW_LINKS = False
    start = perf_counter()
    tree = doorstop.build(root=str(root))
    tree.load()
    loaded = perf_counter()
    issues = list(tree.get_issues())
    checked = perf_counter()
    graph = project_report(root, tree)
    audited = perf_counter()
    output = root / "docs"
    publish(tree, str(output), ext=".md", matrix=False)
    published = perf_counter()
    if issues or graph["graph"]["findings"]:
        raise RuntimeError((issues[:3], graph["graph"]["findings"][:3]))
    if len(graph["nodes"]) != 2 * pairs or len(graph["edges"]) != pairs:
        raise RuntimeError("wrong graph size")
    for prefix in ("REQ", "TST"):
        text = (output / f"{prefix}.md").read_text(encoding="utf-8")
        if any(f"{prefix}{i:06}" not in text for i in (1, pairs)):
            raise RuntimeError("missing published records")
    return {
        "items": 2 * pairs,
        "links": pairs,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "load_s": round(loaded - start, 3),
        "validate_s": round(checked - loaded, 3),
        "audit_s": round(audited - checked, 3),
        "publish_md_s": round(published - audited, 3),
    }


def main():
    """Create and discard a disposable project. Use --pairs to select its size."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=int, default=10000)
    args = parser.parse_args()
    if args.pairs < 1:
        parser.error("expected a positive pair count")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        generate(root, args.pairs)
        print(json.dumps(measure(root, args.pairs), indent=2))


if __name__ == "__main__":
    main()
