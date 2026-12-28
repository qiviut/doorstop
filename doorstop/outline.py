# SPDX-License-Identifier: LGPL-3.0-only

"""Preview a complete list or nested YAML outline before changing document levels."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

import doorstop
from doorstop.core.transactions import replace_batch
from doorstop.core.types import Level


def _compact(branch):
    """Keep each UID on a single line including owners of subsections."""
    return [{uid: _compact(children)} if children else uid for uid, children in branch]


def current(document):
    """Export all items, retaining existing subtrees and each item's own file."""
    roots: list = []
    children: dict = {}
    for item in sorted(document):
        key = tuple(item.level)
        branch = children[key] = []
        children.get(key[:-1], roots).append((str(item.uid), branch))
    return _compact(roots)


def _flatten(sequence, parent=()):
    """Walk a YAML node tree before duplicate mapping keys can be discarded."""
    if not isinstance(sequence, yaml.SequenceNode) or not sequence.value:
        raise ValueError("an outline must be a nonempty list")
    for index, entry in enumerate(sequence.value, 1):
        children = None
        if isinstance(entry, yaml.MappingNode):
            if len(entry.value) != 1:
                raise ValueError("expected a single UID per branch")
            entry, children = entry.value[0]
        if not isinstance(entry, yaml.ScalarNode):
            raise TypeError("expected an item UID")
        level = (*parent, index)
        yield entry.value, level
        if children is not None:
            yield from _flatten(children, level)


def _plan(document, text):
    """Validate complete exact membership before preparing any writes."""
    source = list(document)
    items = {str(item.uid): item for item in source}
    if len(source) != len({item.uid for item in source}):
        raise ValueError("document contains duplicate UIDs")
    plan = []
    for uid, parts in _flatten(yaml.compose(text, Loader=yaml.SafeLoader)):
        if uid not in items:
            raise ValueError(f"duplicate or unknown item: {uid}")
        item = items.pop(uid)
        level = Level(parts, heading=item.level.heading)
        plan.append((item, level))
    if items:
        raise ValueError("missing items: " + ", ".join(sorted(items)))
    return plan


def _render(item, level, original, staging):
    """Use the native YAML or Markdown writer and reload to check the metadata."""
    path = staging / Path(item.path).name
    path.write_bytes(original)
    draft = doorstop.Item(
        item.document, str(path), root=item.root, itemformat=item.itemformat, auto=False
    )
    draft.load()
    expected = draft.data
    expected["level"] = level.yaml
    draft.level = level
    draft.save()
    draft.load(reload=True)
    if draft.data != expected:
        raise ValueError(f"{item.uid}: serialization would alter other attributes")
    return path.read_bytes()


def reorder(document, text, apply=None):
    """Preview the proposed levels or apply the exact reviewed preview."""
    root = Path(document.root).resolve()
    plan = _plan(document, text)
    fingerprint = hashlib.sha256(text.encode("utf-8"))
    changes, edits = [], []
    for item, level in plan:
        path = Path(item.path)
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError(f"{item.uid}: item path outside the project or symlink")
        path = path.resolve()
        old = path.read_bytes()
        fingerprint.update(str(path).encode("utf-8"))
        fingerprint.update(hashlib.sha256(old).digest())
        if str(item.level) != str(level):
            changes.append(
                {"uid": str(item.uid), "before": str(item.level), "after": str(level)}
            )
            edits.append((item, level, path, old))
    token = fingerprint.hexdigest()
    if apply is not None:
        if apply != token:
            raise ValueError("outline or source changed, preview again")
        with TemporaryDirectory(dir=root, prefix=".ds-outline-") as temp:
            batch = [
                (path, old, _render(item, level, old, Path(temp)))
                for item, level, path, old in edits
            ]
        replace_batch(batch)
        for item, _, _, _ in edits:
            item.load(reload=True)
    return {"changes": changes, "preview_id": token, "applied": apply is not None}


def main():
    """Print an outline, preview proposed changes, or apply a specific preview."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", help="document prefix")
    parser.add_argument("outline", type=Path, nargs="?", help="new outline file")
    parser.add_argument("--apply", metavar="PREVIEW_ID")
    args = parser.parse_args()
    try:
        doc = doorstop.build(root=str(Path.cwd())).find_document(args.prefix)
        if args.outline:
            raw = args.outline.read_text(encoding="utf-8")
            print(json.dumps(reorder(doc, raw, args.apply), indent=2))
        elif args.apply is not None:
            parser.error("--apply requires an outline file")
        else:
            print(yaml.safe_dump(current(doc), allow_unicode=True), end="")
    except (
        ValueError,
        TypeError,
        OSError,
        yaml.YAMLError,
        doorstop.DoorstopError,
    ) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
