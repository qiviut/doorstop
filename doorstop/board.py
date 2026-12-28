# SPDX-License-Identifier: LGPL-3.0-only

"""Preview and apply a Northstar proposal against a protected Doorstop report."""

import argparse
import hashlib
import json
from collections import defaultdict
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from tempfile import TemporaryDirectory

import doorstop
from doorstop import assurance
from doorstop.assurance import _canonical, _inventory, project_report
from doorstop.core.transactions import replace_batch
from doorstop.core.types import Text
from doorstop.core.verification import coverage_edges, read_json, uncovered


def _native(raw):
    """Map board-internal IDs to exact external UIDs, never display labels."""
    if _canonical(raw.get("version")) != "1":
        raise ValueError("unsupported Northstar board version")
    graph = raw["graph"]
    ids, nodes, edges = {}, [], []
    for node in graph["nodes"]:
        key, uid = node["id"], node["externalId"]
        if not isinstance(key, str) or not key or key in ids:
            raise ValueError("invalid or duplicate internal node ID")
        ids[key] = uid
        attrs = node["attributes"].copy()
        if "id" in attrs:
            raise ValueError("reserved node ID")
        label = node["label"]
        if label != attrs["label"]:
            prefix = f"{uid} | "
            if not isinstance(label, str) or not label.startswith(prefix):
                raise ValueError(f"rename with '{prefix}' followed by the new text")
            attrs["text"] = label[len(prefix) :]
        nodes.append({"id": uid, **attrs})
    edge_ids = set()
    for edge in graph["edges"]:
        key = edge["id"]
        if not isinstance(key, str) or not key or key in edge_ids:
            raise ValueError("invalid or duplicate internal edge ID")
        edge_ids.add(key)
        attrs = edge.get("attributes", {})
        if set(attrs).intersection({"source", "target"}):
            raise ValueError("reserved edge endpoints")
        if "label" in attrs and edge.get("rel") != attrs["label"]:
            raise ValueError("cannot relabel an existing link")
        if edge.get("rel", "") not in ("", "traces to"):
            raise ValueError("use an unlabeled link or 'traces to'")
        edges.append({"source": ids[edge["from"]], "target": ids[edge["to"]], **attrs})
    return {
        "directed": graph["directed"],
        "multigraph": graph["multigraph"],
        "graph": graph["attributes"],
        "nodes": nodes,
        "edges": edges,
    }


def _body(graph):
    """Keep every non-inventory field in the comparison."""
    return _canonical({k: v for k, v in graph.items() if k not in ("nodes", "edges")})


def _check_topology(items, links, test_document, scope):
    """Do not introduce a cycle, orphan a child or drop the last scoped test path."""
    order: TopologicalSorter[str] = TopologicalSorter()
    parents = set()
    required = {uid for uid, item in items.items() if item.active and item.normative}
    for child, parent in links:
        if child in required:
            parents.add(child)
            order.add(child, parent)
    try:
        order.prepare()
    except CycleError as exc:
        raise ValueError("cycle: " + " -> ".join(exc.args[1])) from exc
    for uid in sorted(required - parents):
        item = items[uid]
        if item.document.parent and not item.derived:
            raise ValueError(f"{uid}: cannot remove the last parent")
    if test_document:
        tests = {
            uid for uid in required if str(items[uid].document.prefix) == test_document
        }
        paths = [{**edge, "suspect": False} for edge in links.values()]
        missing = uncovered(required, tests, coverage_edges(paths, tests, scope))
        if missing:
            raise ValueError("lost test path to " + ", ".join(missing))


def _check_links(existing, proposed, items):
    """Reject imported stamps, changed metadata and silent metadata loss."""
    added: dict[str, list[str]] = defaultdict(list)
    removed: dict[str, list[str]] = defaultdict(list)
    for pair, old in existing.items():
        if pair not in proposed:
            if "attributes" in old:
                raise ValueError(
                    f"{pair}: remove the link's attributes in Doorstop first"
                )
            removed[pair[0]].append(pair[1])
        elif _canonical(proposed[pair]) != _canonical(old):
            raise ValueError(f"{pair}: link metadata changed")
    for child, parent in proposed.keys() - existing.keys():
        edge = proposed[child, parent]
        if (
            set(edge) - {"source", "target", "label", "rel"}
            or edge.get("rel", "") not in ("", "traces to")
            or edge.get("label", "") not in ("", "traces to")
        ):
            raise ValueError(f"{child} -> {parent}: new links cannot import metadata")
        for uid in (child, parent):
            if not items[uid].active or not items[uid].normative:
                raise ValueError(f"{uid}: invalid link endpoint")
        added[child].append(parent)
    return added, removed


def _plan(original, proposal, items):
    """Only item text and authored directed links can change."""
    if proposal.get("format") == "northstar-board":
        proposal = _native(proposal)
    old_nodes, old_edges = _inventory(original)
    nodes, edges = _inventory(proposal)
    if _body(original) != _body(proposal):
        raise ValueError("graph metadata changed")
    if old_nodes.keys() != nodes.keys():
        raise ValueError("node inventory changed")
    added, removed = _check_links(old_edges, edges, items)
    changes = []
    for uid in sorted(nodes):
        original_node, proposed = old_nodes[uid], nodes[uid]
        text = proposed["text"]
        if _canonical({**proposed, "text": original_node["text"]}) != _canonical(
            original_node
        ):
            raise ValueError(f"{uid}: node metadata changed")
        if text == original_node["text"] and uid not in added and uid not in removed:
            continue
        if not original_node["active"] or not original_node["normative"]:
            raise ValueError(f"{uid}: cannot edit an inactive or nonnormative item")
        change = {
            "uid": uid,
            "added": sorted(added[uid]),
            "removed": sorted(removed[uid]),
        }
        if text != original_node["text"]:
            if not isinstance(text, str) or not text.strip() or Text(text) != text:
                raise ValueError(f"{uid}: invalid or noncanonical item text")
            change["text"] = {"before": original_node["text"], "after": text}
        changes.append(change)
    _check_topology(
        items, edges, original["graph"].get("test_document"), original["graph"]["scope"]
    )
    return changes


def _current(root, original, policy):
    """Audit actual project files and evidence with the original policy."""
    graph = original["graph"]
    if graph["findings"] != []:
        raise ValueError("baseline has unresolved findings")
    tree = doorstop.build(cwd=str(root), root=str(root))
    current = project_report(
        root, tree, graph["scope"], policy, graph.get("test_document")
    )
    if _body(current) != _body(original) or any(assurance.changes(original, current)):
        raise ValueError("stale baseline, project, policy or evidence")
    return {str(item.uid): item for doc in tree for item in doc}


def _render(item, original, change, directory):
    """Use Doorstop's own serializer on an isolated copy, then verify its reload."""
    path = directory / Path(item.path).name
    path.write_bytes(original)
    draft = doorstop.Item(
        item.document, str(path), root=item.root, itemformat=item.itemformat, auto=False
    )
    draft.load()
    if "text" in change:
        draft.text = change["text"]["after"]
    for parent in change["removed"]:
        draft.unlink(parent)
    for parent in change["added"]:
        draft.link(parent)
    expected = draft.data
    draft.save()
    draft.load(reload=True)
    if draft.data != expected or draft.reviewed:
        raise ValueError(f"{draft.uid}: edit would not round-trip unreviewed")
    return path.read_bytes()


def _apply(root, original, policy, changes, items):
    """Prepare all items before touching the first one and restore on failure."""
    nodes, _ = _inventory(original)
    batch = []
    with TemporaryDirectory(dir=root, prefix=".ds-board-") as temp:
        for change in changes:
            uid = change["uid"]
            item = items[uid]
            path = Path(item.path).absolute()
            if path.resolve() != path or not path.is_relative_to(root):
                raise ValueError(f"{uid}: item path outside project or symlink")
            old = path.read_bytes()
            if hashlib.sha256(old).hexdigest() != nodes[uid]["sha256"]:
                raise ValueError(f"{uid}: changed during preview")
            batch.append((path, old, _render(item, old, change, Path(temp))))
    _current(root, original, policy)
    replace_batch(batch)


def exchange(root, baseline, edited, *, rules=None, apply=None):
    """Preview a proposal, or revalidate and apply the exact previously shown change."""
    root = Path(root).resolve()
    original = read_json(Path(baseline))
    proposal = read_json(Path(edited))
    policy = read_json(Path(rules)) if rules else {}
    try:
        items = _current(root, original, policy)
        changes = _plan(original, proposal, items)
        key = _canonical([str(root), original, proposal, policy, changes])
        token = hashlib.sha256(key.encode()).hexdigest()
        if apply is not None:
            if apply != token:
                raise ValueError("proposal or baseline changed, preview again")
            if changes:
                _apply(root, original, policy, changes, items)
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ValueError(f"invalid board or baseline: {exc}") from exc
    return {
        "changes": changes,
        "preview_id": token,
        "applied": apply is not None and bool(changes),
    }


def main():
    """Use a separate, reviewed source report and one edited graph or board."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="protected original audit report")
    parser.add_argument(
        "edited", type=Path, help="edited node-link JSON or Northstar board"
    )
    parser.add_argument("--rules", type=Path, help="same policy as the baseline")
    parser.add_argument(
        "--apply", metavar="PREVIEW_ID", help="apply this exact preview"
    )
    args = parser.parse_args()
    try:
        response = exchange(
            Path.cwd(), args.baseline, args.edited, rules=args.rules, apply=args.apply
        )
    except (ValueError, OSError, doorstop.DoorstopError) as exc:
        parser.error(str(exc))
    print(json.dumps(response, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
