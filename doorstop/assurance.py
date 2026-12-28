"""Read-only trace audit and directed Northstar node-link export."""

import argparse
import hashlib
import json
import re
import subprocess
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

import doorstop


def digest(path):
    """Fingerprint all source bytes, including unconfigured custom attributes."""
    fingerprint = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            fingerprint.update(block)
    return fingerprint.hexdigest()


def evidence(root, record, scope):
    """Check a single declared artifact, without interpreting its contents."""
    if not isinstance(record, dict) or record.get("scope") != scope:
        return "unknown scope"
    return check_file(root, record.get("path"), record.get("sha256"))


def check_file(root, name, expected):
    """Check one file under the project root, without altering the source."""
    if not isinstance(name, str) or not name or Path(name).is_absolute():
        return "invalid evidence path"
    try:
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return "missing or external evidence"
        if digest(path) != expected:
            return "evidence digest mismatch"
    except (OSError, ValueError, RuntimeError):
        return "unreadable evidence"
    return None


def reference_issues(root, item):
    """Verify native reference hashes without refreshing the review stamp."""
    required = item.document.extensions.get("item_sha_required", False)
    for reference in item.references or []:
        if not required and "sha" not in reference:
            continue
        name = reference.get("path")
        expected = reference.get("sha")
        error = (
            check_file(root, name, expected) if expected else "missing reference digest"
        )
        if error:
            yield f"{name}: {error}"


def report(root, items, scope=None, rules=None):
    """Preserve authored links independently of declared evidence."""
    root = Path(root).resolve()
    nodes, edges = [], []
    findings: list[str] = []
    index = {}
    graph: TopologicalSorter[str] = TopologicalSorter()
    for item in items:
        uid = str(item.uid)
        if item.uid in index:
            raise ValueError(f"duplicate UID {uid}")
        index[item.uid] = item

    for item in sorted(index.values(), key=lambda i: str(i.uid)):
        uid = str(item.uid)
        path = Path(item.path).resolve()
        data = item.data
        required = item.active and item.normative
        problems = []
        node = {
            "id": uid,
            "label": uid,
            "text": str(item.text),
            "active": item.active,
            "normative": item.normative,
            "path": path.relative_to(root).as_posix(),
            "sha256": digest(path),
            "reviewed": data.get("reviewed") == str(item.stamp(links=True)),
        }
        nodes.append(node)
        if required:
            graph.add(uid)
            problems.extend(reference_issues(root, item))
            tracked = set(rules or {})
            if scope:
                tracked.add("assurance")
            for name in sorted(tracked.difference(item.document.extended_reviewed)):
                problems.append(f"attribute excluded from review {name}")
            if not node["reviewed"]:
                problems.append("unreviewed")
            if item.document.parent and not item.derived and not item.links:
                problems.append("no parent")
            for key, allowed in (rules or {}).items():
                if key not in data or not any(
                    type(data[key]) is type(v) and data[key] == v for v in allowed
                ):
                    problems.append(f"invalid attribute {key}")
            if scope:
                record = item.get("assurance")
                error = evidence(root, record, scope)
                node["artifact_status"] = error or "digest matched"
                if error:
                    problems.append(error)
                else:
                    node["artifact"] = {
                        k: record[k] for k in ("path", "scope", "sha256")
                    }
        for link in item.links:
            parent = index.get(link)
            if parent is None:
                problems.append(f"missing parent {link}")
                continue
            target = str(parent.uid)
            suspect = link.stamp != parent.stamp()
            edges.append(
                {
                    "source": uid,
                    "target": target,
                    "label": "traces to",
                    "suspect": suspect,
                }
            )
            if required:
                graph.add(uid, target)
                if not parent.active or not parent.normative:
                    problems.append(f"inactive or nonnormative parent {target}")
                if suspect:
                    problems.append(f"suspect parent {target}")
        findings.extend(f"{uid}: {problem}" for problem in problems)
    try:
        graph.prepare()
    except CycleError as exc:
        findings.append("cycle: " + " -> ".join(exc.args[1]))
    return {
        "directed": True,
        "multigraph": False,
        "graph": {
            "name": "Doorstop",
            "scope": scope,
            "findings": sorted(findings),
            "rules_sha256": hashlib.sha256(
                json.dumps(rules or {}, sort_keys=True, allow_nan=False).encode()
            ).hexdigest(),
        },
        "nodes": nodes,
        "edges": sorted(edges, key=lambda e: (e["source"], e["target"])),
    }


def changes(before, after):
    """Identify changed, added, moved and removed files by stable UID."""

    def inventory(snapshot):
        entries = {n["id"]: (n["path"], n["sha256"]) for n in snapshot["nodes"]}
        if not entries or len(entries) != len(snapshot["nodes"]):
            raise ValueError("empty or ambiguous inventory")
        return entries

    if before["graph"].get("rules_sha256") != after["graph"]["rules_sha256"]:
        yield "audit rules changed"
    if before["graph"].get("configuration") != after["graph"].get("configuration"):
        yield "document configuration changed"
    previous, current = inventory(before), inventory(after)
    for uid in sorted(previous.keys() | current.keys()):
        if uid not in current:
            yield f"{uid}: removed"
        elif uid not in previous:
            yield f"{uid}: added"
        elif current[uid] != previous[uid]:
            yield f"{uid}: changed"


def main():
    """Emit JSON or a Git record without checking out another revision."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", help="require matching artifact records")
    parser.add_argument("--rules", type=Path, help="JSON attribute allowlists")
    parser.add_argument(
        "--baseline", type=Path, help="compare with a previously reviewed graph"
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--history", type=Path, help="tracked item path")
    actions.add_argument("--diff", nargs=2, metavar=("BASE", "HEAD"))
    args = parser.parse_args()
    if (args.history or args.diff) and any(
        option is not None for option in (args.scope, args.rules, args.baseline)
    ):
        parser.error("Git inspection cannot run audit checks")
    if args.history:
        return subprocess.call(
            [
                "git",
                "--literal-pathspecs",
                "log",
                "--follow",
                "--format=fuller",
                "-p",
                "--",
                str(args.history),
            ]
        )
    if args.diff:
        for revision in args.diff:
            if (
                not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", revision)
                or subprocess.check_output(
                    ["git", "cat-file", "-t", revision], text=True
                ).strip()
                != "commit"
            ):
                parser.error("expected full Git commit IDs")
        return subprocess.call(
            ["git", "diff", "--no-ext-diff", "--no-textconv", *args.diff, "--"]
        )
    if args.scope is not None and not args.scope.strip():
        parser.error("scope cannot be blank")
    rules = json.loads(args.rules.read_text(encoding="utf-8")) if args.rules else {}
    if not isinstance(rules, dict) or not all(
        isinstance(v, list) and v for v in rules.values()
    ):
        parser.error("expected a JSON object of nonempty arrays")
    root = Path.cwd()
    tree = doorstop.build(root=str(root))
    result = report(root, (item for doc in tree for item in doc), args.scope, rules)
    sources = {Path(path).resolve() for doc in tree for path in doc.config_sources}
    if any(not path.is_relative_to(root) for path in sources):
        parser.error("configuration outside the project cannot be baselined")
    result["graph"]["configuration"] = {
        path.relative_to(root).as_posix(): digest(path) for path in sorted(sources)
    }
    if not any(n["active"] and n["normative"] for n in result["nodes"]):
        parser.error("no active normative items")
    if args.baseline:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        if baseline["graph"]["scope"] != args.scope:
            parser.error("baseline scope mismatch")
        if baseline["graph"]["findings"]:
            parser.error("baseline has unresolved findings")
        result["graph"]["findings"].extend(changes(baseline, result))
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(bool(result["graph"]["findings"]))


if __name__ == "__main__":
    raise SystemExit(main())
