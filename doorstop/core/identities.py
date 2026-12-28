# SPDX-License-Identifier: LGPL-3.0-only

"""Reserve issued UIDs across item deletion, process restarts and document moves."""

import json
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path

import yaml

from doorstop import settings
from doorstop.common import DoorstopError
from doorstop.core.config_loader import load_config
from doorstop.core.transactions import replace_batch
from doorstop.core.types import UID
from doorstop.core.verification import read_json

FILENAME = ".doorstop-ids.json"


class IdentityError(DoorstopError):
    """An identity cannot be issued, or the ledger is unsafe to update."""


def _checked(values):
    """Reject malformed or repeated identities including numeric aliases."""
    if not isinstance(values, list):
        raise IdentityError("expected an array of UIDs")
    result = set()
    for value in values:
        if not isinstance(value, str) or Path(value).name != value or ":" in value:
            raise IdentityError(f"invalid identity: {value!r}")
        uid = UID(value)
        uid.check()
        if uid in result:
            raise IdentityError(f"duplicate identity: {uid}")
        result.add(uid)
    return result


def _read(path):
    """Read the complete ledger or refuse to allocate an ID."""
    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError("expected a local regular file")
        data = read_json(path)
        if (
            not isinstance(data, dict)
            or set(data) != {"version", "live", "retired"}
            or data["version"] != 1
            or isinstance(data["version"], (bool, float))
        ):
            raise ValueError("unknown identity ledger format")
        live = _checked(data["live"])
        retired = _checked(data["retired"])
        if live & retired:
            raise ValueError("overlap between live and retired UIDs")
        return live, retired
    except (OSError, ValueError, DoorstopError) as exc:
        raise IdentityError(f"invalid {path.name}: {exc}") from exc


def _required(document):
    """Prevent a managed document from silently reverting to legacy allocation."""
    if getattr(document, "_loaded", True) is False:
        document.load()
    return getattr(document, "extensions", {}).get("uid_registry") is True


def ledger(document):
    """Return the ledger path only for managed projects."""
    if not isinstance(getattr(document, "root", None), (str, os.PathLike)):
        return None
    path = Path(document.root) / FILENAME
    if path.is_symlink():
        raise IdentityError(f"unsafe identity ledger: {path}")
    if path.exists():
        return path
    tree = getattr(document, "tree", None)
    if _required(document) or (tree and _required(getattr(tree, "document", None))):
        raise IdentityError(f"missing {FILENAME}, restore it before making changes")
    return None


@contextmanager
def _transaction(path, tree, initial=None):
    """Write through an exclusive sibling file, keeping the original on error."""
    pending = path.with_name(path.name + ".lock")
    try:
        stream = pending.open("x", encoding="utf-8")
    except OSError as exc:
        raise IdentityError(f"cannot lock {path}: {exc}") from exc
    replaced = False
    try:
        with stream:
            if initial is not None and (path.exists() or path.is_symlink()):
                raise IdentityError(f"ledger already exists: {path}")
            live, retired = initial if initial is not None else _read(path)
            yield live, retired
            data = {
                "version": 1,
                "live": sorted(map(str, live)),
                "retired": sorted(map(str, retired)),
            }
            json.dump(data, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        pending.replace(path)
        replaced = True
    except OSError as exc:
        raise IdentityError(f"cannot update {path}: {exc}") from exc
    finally:
        if not replaced:
            pending.unlink(missing_ok=True)
    if tree and settings.ADDREMOVE_FILES:
        if initial is None:
            tree.vcs.mark_edited(str(path))
        else:
            tree.vcs.add(str(path))


def _historical(tree):
    """Find plausible item names under current document prefixes across all refs."""

    def git(*args):
        return subprocess.check_output(["git", "-C", tree.root, *args])

    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise IdentityError("migrate from a complete Git clone")
    if git("rev-parse", "--show-prefix").strip():
        raise IdentityError("run identity migration from the repository root")
    prefixes = {str(doc.prefix).lower() for doc in tree}
    starts = tuple(str(doc.prefix).lower() + doc.sep for doc in tree)
    history = git("log", "--all", "--format=", "--name-only", "--no-renames", "-z")
    for name in history.split(b"\0"):
        path = Path(os.fsdecode(name))
        if path.suffix.lower() not in {".md", ".yml", ".yaml"}:
            continue
        uid = UID(path.stem)
        try:
            uid.check()
        except DoorstopError:
            continue
        stem = path.stem.lower()
        if str(uid.prefix).lower() in prefixes or any(
            stem.startswith(start) and stem[len(start) :].isdigit() for start in starts
        ):
            yield uid


def _guard(path, original):
    """Insert only the required flag, preserving includes, comments and line endings."""
    text = original.decode("utf-8")
    config, sources = load_config(text, path)
    extensions = config.get("extensions", {})
    if "uid_registry" in extensions:
        raise IdentityError(
            "uid_registry already configured, restore the original ledger"
        )
    node = yaml.compose(text, Loader=yaml.SafeLoader)
    clause = "extensions: {uid_registry: true}"
    if node is None:
        updated = text + "\n" + clause + "\n"
    else:
        for key, entry in node.value:
            if key.value == "extensions":
                node = entry
                clause = "uid_registry: true"
                break
        if not isinstance(node, yaml.MappingNode):
            raise IdentityError("put extensions in a local mapping before migration")
        start = node.start_mark
        if node.flow_style:
            offset = start.index + 1
            insertion = clause + (", " if node.value else "")
        else:
            offset = start.index
            newline = "\r\n" if "\r\n" in text else "\n"
            insertion = clause + newline + " " * start.column
        updated = text[:offset] + insertion + text[offset:]
    config["extensions"] = {**extensions, "uid_registry": True}
    if load_config(updated, path) != (config, sources):
        raise IdentityError("migration would change other configuration")
    return updated.encode("utf-8")


def initialize(tree, from_git=False):
    """Create the initial inventory, optionally retiring previously seen IDs."""
    live = _checked([str(item.uid) for doc in tree for item in doc])
    retired = set(_historical(tree)) - live if from_git else set()
    path = Path(tree.root) / FILENAME
    config = Path(tree.document.config)
    if config.is_symlink() or not config.resolve().is_relative_to(
        path.parent.resolve()
    ):
        raise IdentityError(f"unsafe document configuration: {config}")
    config = config.resolve()
    with _transaction(path, tree, (live, retired)):
        original = config.read_bytes()
        replacement = _guard(config, original)
        try:
            replace_batch([(config, original, replacement)])
        except ValueError as exc:
            raise IdentityError(str(exc)) from exc
    tree.document.extensions["uid_registry"] = True
    if settings.ADDREMOVE_FILES:
        tree.vcs.mark_edited(str(config))
    return path


def allocated(document):
    """Return all identities allocated in this project, including inactive items."""
    path = ledger(document)
    if path is None:
        return set()
    live, retired = _read(path)
    return live | retired


def reserve(document, value):
    """Persist a reservation before creating an item, including direct imports."""
    path = ledger(document)
    if path is not None:
        uid = _checked([str(value)]).pop()
        with _transaction(path, document.tree) as (live, retired):
            if uid in live or uid in retired:
                raise IdentityError(f"UID already issued: {uid}")
            live.add(uid)


def retire(document, uid):
    """Never release an identity, including when the item was added by hand."""
    path = ledger(document)
    if path is not None:
        with _transaction(path, document.tree) as (live, retired):
            live.discard(uid)
            retired.add(uid)


def issues(tree):
    """Check actual files against the inventory without repairing either side."""
    try:
        path = Path(tree.root) / FILENAME
        if not path.exists() and not path.is_symlink():
            if any(_required(doc) for doc in tree):
                yield IdentityError(f"missing {FILENAME}")
            return
        live, retired = _read(path)
        actual = _checked([str(item.uid) for doc in tree for item in doc])
        for uid in sorted(actual - live):
            problem = "retired UID reused" if uid in retired else "unregistered UID"
            yield IdentityError(f"{uid}: {problem}")
        for uid in sorted(live - actual):
            yield IdentityError(f"{uid}: registered item missing")
    except DoorstopError as exc:
        yield exc
