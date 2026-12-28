"""Read-only trace audit and directed Northstar node-link export."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

import doorstop
from doorstop.core import identities
from doorstop.core.policy import check_item, policy
from doorstop.core.publication import read_git, require_commit
from doorstop.core.reviews import relationships
from doorstop.core.verification import (
    check_file,
    coverage_edges,
    digest,
    read_json,
    test_result,
    uncovered,
)


def evidence(root, record, scope):
    """Check a single declared artifact, without interpreting its contents."""
    if not isinstance(record, dict) or record.get("scope") != scope:
        return "unknown scope"
    return check_file(root, record.get("path"), record.get("sha256"))


def _anchor(path, keyword):
    """Require one unambiguous Doorstop keyword location in the reviewed file."""
    if not isinstance(keyword, str) or not keyword.strip():
        return None, "invalid keyword"
    pattern = re.compile(r"(\b|\W)" + re.escape(keyword) + r"(\b|\W)")
    match = None
    try:
        with path.open(encoding="utf-8") as source:
            for number, line in enumerate(source, 1):
                if pattern.search(line):
                    if match is not None:
                        return None, "ambiguous keyword"
                    match = number
    except (OSError, UnicodeError):
        return None, "unreadable keyword source"
    return (match, None) if match else (None, "keyword not found")


def _references(root, item, node, problems, strict=False):
    """Export declared references and locate anchors only after checking bytes."""
    if item.ref:
        node["ref"] = str(item.ref)
        if strict:
            problems.append("legacy ref cannot establish source identity")
    if not item.references:
        return
    node["references"] = []
    required = strict or item.document.extensions.get("item_sha_required", False)
    for reference in item.references:
        entry = {
            key: reference[key]
            for key in ("type", "path", "keyword", "sha")
            if key in reference
        }
        node["references"].append(entry)
        if not item.active or not item.normative:
            continue
        if not required and "sha" not in reference:
            continue
        name = reference.get("path")
        expected = reference.get("sha")
        error = (
            check_file(root, name, expected) if expected else "missing reference digest"
        )
        if not error and reference.get("keyword") is not None:
            line, error = _anchor(root / name, reference["keyword"])
            if line:
                entry["line"] = line
        if error:
            problems.append(f"{name}: {error}")


def reference_issues(root, item):
    """Return file and keyword findings for the sample item validator."""
    problems: list[str] = []
    _references(root, item, {}, problems)
    return problems


def _artifact(root, record, scope, node, require_test, cache):
    """Attach a scoped declaration with a separate result for a named test."""
    error = evidence(root, record, scope)
    node["artifact_status"] = error or "digest matched"
    if error:
        return error
    node["artifact"] = {
        k: record[k] for k in ("path", "scope", "sha256", "test") if k in record
    }
    if require_test or "test" in record:
        error = test_result(root, record, node["id"], cache)
        node["test_status"] = error or "passed"
    return error


def report(root, items, scope=None, rules=None, test_document=None):
    """Preserve authored links independently of declared evidence."""
    root = Path(root).resolve()
    if test_document is not None and (not scope or not test_document.strip()):
        raise ValueError("test document needs a prefix and scope")
    rules = policy({} if rules is None else rules, scope, test_document)
    required_ids, tests, passing = set(), set(), set()
    runs: dict = {}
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
        problems: list[str] = []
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
        _references(root, item, node, problems, required and "$profile" in rules)
        nodes.append(node)
        if required:
            graph.add(uid)
            required_ids.add(uid)
            is_test = str(item.document.prefix) == test_document
            if is_test:
                tests.add(uid)
            problems.extend(check_item(item, node, rules, scope))
            if not node["reviewed"]:
                problems.append("unreviewed")
            if item.document.parent and not item.derived and not item.links:
                problems.append("no parent")
            if scope:
                error = _artifact(
                    root, item.get("assurance"), scope, node, is_test, runs
                )
                if error:
                    problems.append(error)
        try:
            attributes = relationships(item)
        except ValueError as exc:
            problems.append(str(exc))
            attributes = {}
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
                    **({"attributes": attributes[link]} if link in attributes else {}),
                }
            )
            if required:
                graph.add(uid, target)
                if not parent.active or not parent.normative:
                    problems.append(f"inactive or nonnormative parent {target}")
                if suspect:
                    problems.append(f"suspect parent {target}")
        if uid in tests and not problems:
            passing.add(uid)
        findings.extend(f"{uid}: {problem}" for problem in problems)
    try:
        graph.prepare()
    except CycleError as exc:
        findings.append("cycle: " + " -> ".join(exc.args[1]))
    if test_document:
        if not tests:
            findings.append(f"{test_document}: no active normative tests")
        paths = coverage_edges(edges, tests, scope)
        if "$profile" in rules:
            requirements = required_ids - tests
            if not requirements:
                findings.append("profile requires active normative requirements")
            linked = {
                edge["source"]
                for edge in paths
                if not edge["suspect"] and edge["target"] in requirements
            }
            for uid in sorted(tests - linked):
                findings.append(f"{uid}: no applicable requirement link")
        for uid in uncovered(required_ids, passing, paths):
            if uid not in tests:
                findings.append(f"{uid}: no passing test trace")
    return {
        "directed": True,
        "multigraph": False,
        "graph": {
            "name": "Doorstop",
            **({"profile": rules["$profile"]} if "$profile" in rules else {}),
            **({"test_document": test_document} if test_document else {}),
            "scope": scope,
            "findings": sorted(findings),
            "rules_sha256": hashlib.sha256(
                json.dumps(rules or {}, sort_keys=True, allow_nan=False).encode()
            ).hexdigest(),
        },
        "nodes": nodes,
        "edges": sorted(edges, key=lambda e: (e["source"], e["target"])),
    }


def _canonical(value):
    """Compare JSON by type and value, independent of object key order."""
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _inventory(snapshot):
    """Validate identities before indexing, so duplicates cannot be discarded."""
    nodes = {}
    edges = {}
    if not isinstance(snapshot.get("nodes"), list) or not snapshot["nodes"]:
        raise ValueError("empty or invalid node inventory")
    for node in snapshot["nodes"]:
        uid = node.get("id") if isinstance(node, dict) else None
        if not isinstance(uid, str) or not uid:
            raise ValueError("invalid node identity")
        if uid in nodes:
            raise ValueError(f"duplicate node {uid}")
        nodes[uid] = node
    if not isinstance(snapshot.get("edges"), list):
        raise TypeError("invalid link inventory")
    for edge in snapshot["edges"]:
        if not isinstance(edge, dict):
            raise TypeError("invalid link record")
        pair = edge.get("source"), edge.get("target")
        if not all(isinstance(uid, str) and uid in nodes for uid in pair):
            raise ValueError("invalid or missing link endpoint")
        if pair in edges:
            raise ValueError(f"duplicate link {pair[0]} -> {pair[1]}")
        edges[pair] = edge
    return nodes, edges


def _graph_changes(before, after):
    """Compare graph attributes separately from the current audit findings."""
    if any(before.get(flag) is not after[flag] for flag in ("directed", "multigraph")):
        yield "graph structure changed"
    previous, current = before["graph"], after["graph"]
    if previous.get("rules_sha256") != current["rules_sha256"]:
        yield "audit rules changed"
    if _canonical(previous.get("configuration")) != _canonical(
        current.get("configuration")
    ):
        yield "document configuration changed"
    if _canonical(previous.get("test_document")) != _canonical(
        current.get("test_document")
    ):
        yield "test document changed"
    ignored = {"findings", "rules_sha256", "configuration", "test_document"}
    old = {k: v for k, v in previous.items() if k not in ignored}
    new = {k: v for k, v in current.items() if k not in ignored}
    if _canonical(old) != _canonical(new):
        yield "graph attributes changed"


def changes(before, after):
    """Compare file identities, exported data and directed links by stable UID."""
    previous, old_links = _inventory(before)
    current, new_links = _inventory(after)
    yield from _graph_changes(before, after)
    for uid in sorted(previous.keys() | current.keys()):
        if uid not in current:
            yield f"{uid}: removed"
        elif uid not in previous:
            yield f"{uid}: added"
        elif any(previous[uid].get(k) != current[uid][k] for k in ("path", "sha256")):
            yield f"{uid}: changed"
        elif _canonical(previous[uid]) != _canonical(current[uid]):
            yield f"{uid}: exported attributes changed"
    for pair in sorted(old_links.keys() | new_links.keys()):
        label = f"{pair[0]} -> {pair[1]}"
        if pair not in new_links:
            yield f"{label}: link removed"
        elif pair not in old_links:
            yield f"{label}: link added"
        elif _canonical(old_links[pair]) != _canonical(new_links[pair]):
            yield f"{label}: link changed"


def project_report(root, tree, scope=None, rules=None, test_document=None):
    """Audit the same tree and configuration for the CLI and board exchange."""
    root = Path(root).resolve()
    result = report(
        root, (item for doc in tree for item in doc), scope, rules, test_document
    )
    result["graph"]["findings"].extend(str(issue) for issue in identities.issues(tree))
    sources = {Path(path).resolve() for doc in tree for path in doc.config_sources}
    if any(not path.is_relative_to(root) for path in sources):
        raise ValueError("configuration outside the project cannot be baselined")
    result["graph"]["configuration"] = {
        path.relative_to(root).as_posix(): digest(path) for path in sorted(sources)
    }
    if not any(n["active"] and n["normative"] for n in result["nodes"]):
        raise ValueError("no active normative items")
    return result


def _git_inspection(args):
    """Read committed history, rejecting missing paths and partial clones."""
    root = Path.cwd()
    git = ["git", "--no-replace-objects", "--literal-pathspecs"]
    if args.diff:
        base, head = (require_commit(root, value) for value in args.diff)
        return subprocess.call(
            [*git, "diff", "--no-ext-diff", "--no-textconv", base, head, "--"]
        )
    if read_git(root, "rev-parse", "--is-shallow-repository").strip() != "false":
        raise ValueError("complete history requires a non-shallow repository")
    path = args.history
    if args.history_uid:
        item = doorstop.build(root=str(root)).find_item(
            args.history_uid, include_inactive=True
        )
        path = Path(item.path)
    path = path.resolve()
    name = path.relative_to(root).as_posix()
    if (
        path.is_dir()
        or not read_git(
            root, "--literal-pathspecs", "log", "-1", "--format=%H", "--", name
        ).strip()
    ):
        raise ValueError(f"no committed file history for {name}")
    if read_git(
        root, "--literal-pathspecs", "status", "--porcelain", "--", name
    ).strip():
        print("Warning: local changes are outside committed history.", file=sys.stderr)
    return subprocess.call(
        [
            *git,
            "log",
            "--follow",
            "--no-ext-diff",
            "--no-textconv",
            "--format=fuller",
            "-p",
            "--",
            name,
        ]
    )


def main():
    """Emit JSON or a Git record without checking out another revision."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", help="require matching artifact records")
    parser.add_argument(
        "--test-document",
        metavar="PREFIX",
        help="require passing test traces to all active requirements",
    )
    parser.add_argument(
        "--rules", type=Path, help="JSON attribute rules and review policy"
    )
    parser.add_argument(
        "--baseline", type=Path, help="compare with a previously reviewed graph"
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument(
        "--history-uid",
        metavar="UID",
        help="resolve a current item and follow Git renames",
    )
    actions.add_argument("--history", type=Path, help="tracked item path")
    actions.add_argument("--diff", nargs=2, metavar=("BASE", "HEAD"))
    args = parser.parse_args()
    if args.history or args.history_uid or args.diff:
        if any(
            option is not None
            for option in (args.scope, args.rules, args.baseline, args.test_document)
        ):
            parser.error("Git inspection cannot run audit checks")
        try:
            return _git_inspection(args)
        except (ValueError, OSError, doorstop.DoorstopError) as exc:
            parser.error(str(exc))
    if args.scope is not None and not args.scope.strip():
        parser.error("scope cannot be blank")
    if args.test_document is not None and (
        not args.scope or not args.test_document.strip()
    ):
        parser.error("--test-document requires a prefix and --scope")
    try:
        rules = read_json(args.rules) if args.rules else {}
    except (OSError, ValueError) as exc:
        parser.error(f"invalid rules: {exc}")
    root = Path.cwd()
    try:
        tree = doorstop.build(root=str(root))
        result = project_report(root, tree, args.scope, rules, args.test_document)
    except (ValueError, OSError, doorstop.DoorstopError) as exc:
        parser.error(str(exc))
    if args.baseline:
        try:
            baseline = read_json(args.baseline)
            if baseline["graph"]["scope"] != args.scope:
                parser.error("baseline scope mismatch")
            if baseline["graph"]["findings"] != []:
                parser.error("baseline has unresolved findings")
            result["graph"]["findings"].extend(changes(baseline, result))
        except (KeyError, OSError, TypeError, ValueError) as exc:
            parser.error(f"invalid baseline: {exc}")
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(bool(result["graph"]["findings"]))


if __name__ == "__main__":
    raise SystemExit(main())
