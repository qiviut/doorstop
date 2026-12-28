# SPDX-License-Identifier: LGPL-3.0-only
"""Write reviewer decisions after checking the current project files."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from doorstop.core.builder import build
from doorstop.core.reviews import decision, revision, typed_value, valid_record
from doorstop.core.transactions import replace_batch


def _input_path(name):
    """Accept relative includes but refuse redirection through symlinks."""
    path = Path(os.path.abspath(name))
    if path != Path(name).resolve() or not path.is_file():
        raise ValueError(f"approval requires a regular file: {name}")
    return path


def _approval_context(item):
    """Bind a decision to the displayed content, direct parents and their settings."""
    paths = set()
    context = []
    for source in [item, *(item.tree.find_item(link) for link in item.links)]:
        doc = source.document
        path = _input_path(source.path)
        paths.add(path)
        paths.update(_input_path(name) for name in doc.config_sources)
        context.append(
            [
                str(path),
                revision(source),
                source.data["reviewed"],
                # Include defaults and configured review fields even on legacy documents.
                doc._data,  # pylint: disable=protected-access
                doc._attribute_defaults,  # pylint: disable=protected-access
                doc.extended_reviewed,
                doc.publish,
                doc.extensions,
            ]
        )
    try:
        return json.dumps(typed_value(context), allow_nan=False), paths
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("unsupported document settings for approval") from exc


def _updated_item(item, original, records):
    """Serialize an isolated copy without involving the project's VCS."""
    with TemporaryDirectory() as directory:
        path = Path(directory) / Path(item.path).name
        path.write_bytes(original)

        def copy():
            return type(item)(
                item.document,
                str(path),
                root=item.root,
                itemformat=item.itemformat,
                auto=False,
            )

        draft = copy()
        draft.set("approvals", records)
        draft.save()
        draft = copy()
        if (
            revision(draft) != revision(item)
            or draft.data["reviewed"] != item.data["reviewed"]
            or draft.data["reviewed"] != str(draft.stamp(links=True))
            or draft.get("approvals") != records
        ):
            raise ValueError("approval would change the reviewed content")
        return path.read_bytes()


def _append_decision(item, root, reviewer, role, day, minutes):
    """Allow only appends to the history of an otherwise identical cached item."""
    context, paths = _approval_context(item)
    if any(not p.is_relative_to(root) for p in paths):
        raise ValueError("approval inputs must be regular project files")
    originals = {p: p.read_bytes() for p in paths}
    tree = build(cwd=str(root), root=str(root))
    current = tree.find_item(item.uid, include_inactive=True)
    if (context, paths) != _approval_context(current):
        raise ValueError("stale item, parent or configuration: review the item again")
    record = decision(current, reviewer, role, day, minutes)
    prior = item.get("approvals", [])
    history = current.get("approvals", [])
    if (
        not isinstance(prior, list)
        or not all(valid_record(old) for old in prior)
        or history[: len(prior)] != prior
        or any(
            extra["revision"] != record["revision"] for extra in history[len(prior) :]
        )
    ):
        raise ValueError("approval history changed: reload the item")
    target = _input_path(current.path)
    original = originals.pop(target)
    updated = _updated_item(current, original, [*history, record])
    for path, data in originals.items():
        if path.resolve() != path or path.read_bytes() != data:
            raise ValueError(f"concurrent change to {path.name}")
    replace_batch([(target, original, updated)])
    item.load(reload=True)
    return record


def approve(item, reviewer, role, day, minutes):
    """Append an explicit, attributable decision on an already reviewed revision.

    Serialize approval writers and verify the inputs again before atomic replacement.
    Other project editors must stay quiescent during that final check and rename.
    """
    root = Path(item.root).resolve()
    lock = root / ".doorstop-approve.lock"
    try:
        lock.touch(exist_ok=False)
    except FileExistsError as exc:
        raise ValueError("another approval is in progress") from exc
    try:
        return _append_decision(item, root, reviewer, role, day, minutes)
    finally:
        lock.unlink()
