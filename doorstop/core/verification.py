"""Read scoped test receipts and find uncovered ancestors without executing tests."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path


def digest(path):
    """Fingerprint a file, including bytes outside configured attributes."""
    fingerprint = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            fingerprint.update(block)
    return fingerprint.hexdigest()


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


def _unique(pairs):
    """Reject duplicate JSON keys instead of retaining the last observation."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _name(value):
    """Test names and UIDs must be nonempty strings."""
    return isinstance(value, str) and bool(value.strip())


def read_json(path):
    """Read a UTF-8 receipt or baseline with unique object keys."""
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)


def _outcomes(rows):
    """Index a run only when its bindings and results are unambiguous."""
    if not isinstance(rows, list) or not rows:
        return {}, "missing test results"
    names = set()
    outcomes = {}
    for row in rows:
        if not isinstance(row, dict):
            return {}, "invalid test result"
        uid, name = row.get("item"), row.get("name")
        if not _name(uid) or not _name(name):
            return {}, "invalid test binding"
        if uid in outcomes or name in names:
            return {}, "duplicate test binding"
        names.add(name)
        outcomes[uid] = (name, row.get("status"))
    return outcomes, None


def _check_sources(root, run):
    """Verify all declared inputs as well as the run log."""
    log, inputs = run.get("log"), run.get("inputs")
    if not isinstance(log, dict) or not isinstance(inputs, dict) or not inputs:
        return "missing test log or inputs"
    error = check_file(root, log.get("path"), log.get("sha256"))
    if error:
        return f"test log: {error}"
    for name, expected in inputs.items():
        error = check_file(root, name, expected)
        if error:
            return f"test input {name}: {error}"
    return None


def _load_run(root, path, scope):
    """Check bytes behind the receipt, including the runner log and inputs."""
    try:
        run = read_json(path)
    except (OSError, ValueError, RecursionError):
        return {}, "invalid test receipt"
    if not isinstance(run, dict) or run.get("scope") != scope:
        return {}, "test run scope mismatch"
    error = _check_sources(root, run)
    if error:
        return {}, error
    outcomes, error = _outcomes(run.get("tests"))
    if error:
        return {}, error
    code = run.get("exit_code")
    if not isinstance(code, int) or isinstance(code, bool) or code != 0:
        error = "test run did not exit successfully"
    elif any(status != "passed" for _, status in outcomes.values()):
        error = "test run contains unsuccessful results"
    return outcomes, error


def test_result(root, record, uid, cache):
    """Bind a validated receipt to this exact item and fully qualified name."""
    name = record.get("test")
    if not _name(name):
        return "missing test name"
    key = record["path"], record["sha256"], record["scope"]
    if key not in cache:
        cache[key] = _load_run(root, root / record["path"], record["scope"])
    outcomes, error = cache[key]
    if outcomes:
        if uid not in outcomes or outcomes[uid][0] != name:
            return "no matching test result"
        if outcomes[uid][1] != "passed":
            return f"test did not pass: {name}"
    return error


def uncovered(required, tests, edges):
    """Walk current child-to-parent links from passing tests, even on cyclic input."""
    parents = defaultdict(set)
    for edge in edges:
        if not edge["suspect"] and edge["target"] in required:
            parents[edge["source"]].add(edge["target"])
    remaining = required - tests
    pending = list(tests)
    while pending:
        for parent in parents[pending.pop()]:
            if parent in remaining:
                remaining.remove(parent)
                pending.append(parent)
    return sorted(remaining)


def coverage_edges(edges, tests, scope):
    """Only applicable relationships can support a test or refinement claim."""
    eligible = []
    for edge in edges:
        metadata = edge.get("attributes", {})
        if metadata.get("enabled_by", scope) != scope:
            continue
        roles = (
            ("verifies",)
            if edge["source"] in tests
            else ("implements", "refines", "satisfies")
        )
        if "role" not in metadata or metadata["role"] in roles:
            eligible.append(edge)
    return eligible
