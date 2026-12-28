"""Replay captured Isolette evidence and exercise negative controls on temporary copies."""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from replay import APP, EXTRA_TESTS, HERE, LOG, PIN, RUN, native_tests, results

import doorstop
from doorstop import settings


def audit(root, scope, *expected, baseline=None, rules=None):
    """Expect an audit finding, never a crash or a usage error, for a negative case."""
    args = [
        sys.executable,
        "-m",
        "doorstop.assurance",
        "--scope",
        scope,
        "--test-document",
        "TST",
    ]
    if rules:
        args.extend(["--rules", rules])
    if baseline:
        args.extend(["--baseline", baseline])
    run = subprocess.run(args, cwd=root, stdout=subprocess.PIPE, check=False)
    report = json.loads(run.stdout)
    findings = report["graph"]["findings"]
    if (
        run.returncode != int(bool(expected))
        or bool(findings) != bool(expected)
        or not all(any(message in f for f in findings) for message in expected)
    ):
        raise RuntimeError(f"Expected {expected}, got {run.returncode} and {findings}")
    return report


def copy_project(src, dest):
    """Make an isolated project even when reading an archive without Git metadata."""
    root = shutil.copytree(src, dest, ignore=shutil.ignore_patterns(".git"))
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root


def check_profiles(root, scope, nodes):
    """Confirm that host passes cannot supply classifications or independent decisions."""
    for profile, field, other in [
        ("do-178c", "dal", "quality"),
        ("iso-26262", "asil", "safety"),
    ]:
        policy = root.parent / f"{profile}.json"
        policy.write_text(json.dumps({"$profile": profile}), encoding="utf-8")
        findings = audit(root, scope, f"invalid attribute {field}", rules=policy)[
            "graph"
        ]["findings"]
        expected = []
        for uid in nodes:
            expected.extend(
                [
                    f"{uid}: invalid attribute {field}",
                    f"{uid}: missing approval for role verification",
                    f"{uid}: missing approval for role {other}",
                ]
            )
            if not uid.startswith("TST"):
                expected.append(f"{uid}: no passing test trace")
        assert sorted(findings) == sorted(expected)
        print(
            f"{profile} rejected unclassified, unsigned records as expected ({len(findings)} findings)."
        )


def verify(root, variant, northstar):
    """Verify the selected rows, directed chains and optional Northstar exports."""
    run = json.loads((root / RUN).read_bytes())
    scope = run["scope"]
    assert run["source_revision"] == PIN and scope.endswith("/" + variant)
    assert run["variant"] == variant
    cases = native_tests()
    if variant == "supplemented":
        cases += EXTRA_TESTS
    rows = results((root / LOG).read_text(encoding="utf-8"), cases)
    assert rows == run["tests"]
    failed = [row["item"] for row in rows if row["status"] != "passed"]
    negative = variant == "manual-mutant"
    assert failed == (["TST002", "TST003", "TST004"] if negative else [])
    assert (run["exit_code"] != 0) == negative
    errors = [f"{uid}: test did not pass" for uid in failed]
    report = audit(root, scope, *errors)
    assert report == json.loads((root / "report.json").read_bytes())
    nodes = {node["id"]: node for node in report["nodes"]}
    links = {edge["source"]: edge["target"] for edge in report["edges"]}
    assert (
        len(links)
        == len(report["edges"])
        == len(cases) + (6 if len(cases) == 15 else 5)
    )
    assert all(ref["line"] > 0 for node in nodes.values() for ref in node["references"])
    if any("rationale" in node for node in nodes.values()):
        assert all(node["rationale"].strip() for node in nodes.values())
        assert ".doorstop-ids.json" in report["graph"]["configuration"]
        for edge in report["edges"]:
            fields = edge["attributes"]
            assert fields["enabled_by"] == scope
            assert fields["role"] == (
                "verifies" if edge["source"].startswith("TST") else "implements"
            )
    for index, (parent, source, name) in enumerate(cases, 1):
        uid = f"TST{index:03}"
        swr = links[uid]
        assert swr == f"SWR{parent:03}" and links[swr] == f"REQ{parent:03}"
        assert nodes[uid]["artifact"]["test"] == name
        assert nodes[uid]["references"][0]["path"] == source
    print(
        f"{variant} | {len(nodes)} items, {len(links)} links, {len(rows)} tests, {len(failed)} failed, audit exit {int(negative)}"
    )
    if negative:
        return
    if "rationale" in nodes["REQ001"]:
        check_profiles(root, scope, nodes)
    if northstar:
        subprocess.run(
            ["node", HERE / "roundtrip.mjs", northstar, root / "report.json"],
            check=True,
        )
    baseline = "northstar.json" if (root / "northstar.json").exists() else "report.json"
    assert audit(root, scope, baseline=baseline) == report
    if baseline == "northstar.json":
        delta = audit(root, scope, "link added", baseline="deleted-edge.json")
        assert len(delta["graph"]["findings"]) == 1
        print("Accepted Northstar export and rejected the one-link deletion.")


def controls(root):
    """Challenge the audit without a baseline to isolate each individual check."""
    scope = json.loads((root / RUN).read_bytes())["scope"]
    audit(root, scope + "/other", "unknown scope")
    for name, message in [
        (APP, "test input " + APP),
        (LOG, "test log: evidence digest mismatch"),
    ]:
        path = root / name
        original = path.read_bytes()
        path.write_bytes(original + b"\n")
        audit(root, scope, message)
        path.write_bytes(original)
    # A new stamp cannot make a different test's result apply to this item.
    settings.ADDREMOVE_FILES = False
    tree = doorstop.build(root=str(root))
    item = tree.find_item("TST002")
    path = Path(item.path)
    original = path.read_bytes()
    other = tree.find_item("TST003").get("assurance")
    item.set("assurance", other)
    item.review()
    changed = audit(root, scope, "TST002: no matching test result")
    assert "TST002: unreviewed" not in changed["graph"]["findings"]
    path.write_bytes(original)
    audit(root, scope)
    (root / "TST/TST005.yml").unlink()
    audit(root, scope, "SWR003: no passing test trace", "REQ003: no passing test trace")
    print(
        "Rejected wrong scope, modified source, modified log, reassigned named outcome and missing verification branch."
    )


def main():
    """Run the checks against three separately generated projects."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", type=Path, help="parent of manual, supplemented and mutant"
    )
    parser.add_argument(
        "--northstar", type=Path, help="exercise built Northstar adapters live"
    )
    args = parser.parse_args()
    if not __debug__:
        parser.error("run without Python optimization to enable checks")
    with tempfile.TemporaryDirectory() as temp:
        for folder in ("manual", "supplemented", "mutant"):
            root = copy_project(args.directory / folder, Path(temp) / folder)
            verify(
                root, "manual-mutant" if folder == "mutant" else folder, args.northstar
            )
        controls(Path(temp) / "manual")


if __name__ == "__main__":
    main()
