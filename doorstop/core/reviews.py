# SPDX-License-Identifier: LGPL-3.0-only
"""Content-bound item reviews and metadata on authored parent links."""

import hashlib
import json
from datetime import date, datetime

from doorstop.common import DoorstopError
from doorstop.core.types import UID

APPROVAL_FIELDS = {"reviewer", "role", "date", "effort_minutes", "revision"}


def full_review(item):
    """Enable complete review by document policy or use of new assurance fields."""
    return (
        getattr(item.document, "extensions", {}).get("review_all") is True
        or item.get("link_attributes") is not None
        or item.get("rationale") is not None
    )


def typed_value(value):
    """Preserve scalar types and every container boundary independently of YAML style."""
    if isinstance(value, dict):
        pairs = [[typed_value(k), typed_value(v)] for k, v in value.items()]
        return ["mapping", sorted(pairs, key=lambda pair: json.dumps(pair[0]))]
    if isinstance(value, list):
        return ["list", [typed_value(v) for v in value]]
    if isinstance(value, (date, datetime)):
        return [type(value).__name__, value.isoformat()]
    return value


def revision(item, links=True):
    """Include every item field except the attestations themselves.

    Parent stamps exclude upstream links to avoid cascading suspicion beyond
    direct consumers. Review stamps include the exact accepted link versions.
    """
    data = item.data
    data.pop("approvals", None)
    data.pop("reviewed", None)
    if not links:
        data.pop("links", None)
    try:
        payload = json.dumps(
            ["doorstop-review-v2", str(item.uid), typed_value(data)],
            allow_nan=False,
            separators=(",", ":"),
        )
    except (TypeError, ValueError, RecursionError) as exc:
        raise DoorstopError(f"{item.uid}: unsupported review data: {exc}") from exc
    return hashlib.sha256(payload.encode()).hexdigest()


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def relationships(item):
    """Validate all metadata, including aliases and records for missing links."""
    records = item.get("link_attributes", {})
    if not isinstance(records, dict):
        raise ValueError("link_attributes must be a mapping")  # noqa: TRY004
    parents = set(item.links)
    result = {}
    for name, fields in records.items():
        if not _text(name) or ":" in name or UID(name) not in parents:
            raise ValueError(f"link attributes without parent {name}")
        uid = UID(name)
        if uid in result:
            raise ValueError(f"duplicate link attributes for {name}")
        if (
            not isinstance(fields, dict)
            or not fields
            or set(fields) - {"role", "include_text", "enabled_by"}
        ):
            raise ValueError(f"invalid link attributes for {name}")
        if "include_text" in fields and not isinstance(fields["include_text"], bool):
            raise ValueError(f"invalid include_text for {name}")
        for key in ("role", "enabled_by"):
            if key in fields and not _text(fields[key]):
                raise ValueError(f"invalid {key} for {name}")
        result[uid] = fields
    return result


def link_attributes(item, parent_uid):
    """Read the declared attributes on a single edge."""
    return relationships(item).get(UID(parent_uid), {})


def valid_record(record):
    """Check the person, role, calendar day, effort and referenced revision."""
    if not isinstance(record, dict) or set(record) != APPROVAL_FIELDS:
        return False
    if not all(_text(record[key]) for key in ("role", "reviewer", "date", "revision")):
        return False
    minutes = record["effort_minutes"]
    if not isinstance(minutes, int) or isinstance(minutes, bool) or minutes <= 0:
        return False
    try:
        day = date.fromisoformat(record["date"])
    except ValueError:
        return False
    rev = record["revision"]
    return (
        day.isoformat() == record["date"]
        and day <= date.today()
        and len(rev) == 64
        and not set(rev) - set("0123456789abcdef")
    )


def approval_status(item, roles):
    """Return current approvals and findings. Retain older reviews for history."""
    records = item.get("approvals", [])
    if not isinstance(records, list) or not all(valid_record(r) for r in records):
        return [], ["invalid approval record"]
    current = []
    issues = []
    if records:
        expected = revision(item)
        current = [r for r in records if r["revision"] == expected]
        if not current:
            issues.append("stale approvals")
    by_person = {r["reviewer"].strip().casefold() for r in current}
    if len(by_person) != len(current):
        issues.append("duplicate reviewer on current revision")
    for role in sorted(set(roles) - {r["role"] for r in current}):
        issues.append(f"missing approval for role {role}")
    return current, issues


def decision(item, reviewer, role, day, minutes):
    """Check an explicit decision against a freshly loaded item."""
    if not _text(reviewer) or not _text(role):
        raise ValueError("invalid reviewer or role")
    if not item.active or not item.normative:
        raise ValueError("only active normative items can be approved")
    if item.data.get("reviewed") != str(item.stamp(links=True)) or not item.cleared:
        raise ValueError("review the item and resolve suspect links first")
    relationships(item)
    for link in item.links:
        parent = item.tree.find_item(link)
        if not parent.active or not parent.normative:
            raise ValueError(f"invalid parent {link}")
    record = {
        "reviewer": reviewer.strip(),
        "role": role.strip(),
        "date": day,
        "effort_minutes": minutes,
        "revision": revision(item),
    }
    if not valid_record(record):
        raise ValueError("invalid reviewer, role, date or effort")
    current, problems = approval_status(item, ())
    if problems and problems != ["stale approvals"]:
        raise ValueError(problems[0])
    if any(
        r["reviewer"].strip().casefold() == record["reviewer"].casefold()
        for r in current
    ):
        raise ValueError("reviewer already approved this revision")
    return record
