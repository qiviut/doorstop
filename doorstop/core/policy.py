# SPDX-License-Identifier: LGPL-3.0-only
"""Validate typed review policies and evaluate a project's chosen controls."""

import json
import math

from doorstop.core.reviews import approval_status, full_review

# Local verification plans. Neither a standard nor a certification decision.
PROFILES = {
    "do-178c": ("dal", ["verification", "quality"]),
    "iso-26262": ("asil", ["verification", "safety"]),
}
OPTIONS = {"$profile", "$review_roles", "$require_rationale", "$full_review"}


def _number(value):
    return not isinstance(value, bool) and (
        isinstance(value, int) or (isinstance(value, float) and math.isfinite(value))
    )


def _kind(value, kind):
    if kind == "number":
        return _number(value)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "string":
        return isinstance(value, str)
    if kind == "boolean":
        return isinstance(value, bool)
    return False


def _strings(values):
    return isinstance(values, list) and all(
        isinstance(v, str) and v.strip() for v in values
    )


def _validate_field(name, rule):
    if isinstance(rule, list) and rule:
        return
    if not isinstance(rule, dict) or set(rule) - {
        "type",
        "min",
        "max",
        "min_length",
        "choices",
    }:
        raise ValueError(f"invalid rule for {name}")
    kind = rule.get("type")
    if kind not in ("number", "integer", "string", "boolean"):
        raise ValueError(f"unknown type for {name}")
    if "choices" in rule:
        values = rule["choices"]
        if (
            not isinstance(values, list)
            or not values
            or not all(_kind(v, kind) for v in values)
        ):
            raise ValueError(f"invalid choices for {name}")
    if "min_length" in rule:
        length = rule["min_length"]
        if kind != "string" or not _kind(length, "integer") or length < 0:
            raise ValueError(f"invalid min_length for {name}")
    for key in ("min", "max"):
        if key in rule and (
            kind not in ("number", "integer") or not _number(rule[key])
        ):
            raise ValueError(f"invalid {key} for {name}")
    if "min" in rule and "max" in rule and rule["min"] > rule["max"]:
        raise ValueError(f"reversed bounds for {name}")


def policy(rules, scope, test_document):
    """Return the effective rules, enforcing profile minima despite overrides."""
    if not isinstance(rules, dict):
        raise ValueError("rules must be a JSON object")  # noqa: TRY004
    json.dumps(rules, allow_nan=False)
    result = rules.copy()
    for name, rule in rules.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError("invalid attribute name")
        if not name.startswith("$"):
            _validate_field(name, rule)
        elif name not in OPTIONS:
            raise ValueError(f"unknown control {name}")
        elif name in ("$require_rationale", "$full_review") and not isinstance(
            rule, bool
        ):
            raise ValueError(f"expected boolean for {name}")
    roles = rules.get("$review_roles", [])
    if not _strings(roles) or len(set(roles)) != len(roles):
        raise ValueError("expected distinct review roles")
    if "$profile" in rules:
        profile = rules["$profile"]
        if not isinstance(profile, str) or profile not in PROFILES:
            raise ValueError("unknown assurance profile")
        if not scope or not test_document:
            raise ValueError("profiles require --scope and --test-document")
        field, required = PROFILES[profile]
        if field in rules:
            raise ValueError(f"profile already defines {field}")
        result[field] = ["A", "B", "C", "D"]
        result["$review_roles"] = sorted(set(roles) | set(required))
        result["$full_review"] = True
        result["$require_rationale"] = True
    return result


def _matches(value, rule):
    if isinstance(rule, dict):
        if not _kind(value, rule["type"]):
            return False
        if "min" in rule and value < rule["min"]:
            return False
        if "max" in rule and value > rule["max"]:
            return False
        if "min_length" in rule and len(value.strip()) < rule["min_length"]:
            return False
        if "choices" not in rule:
            return True
        rule = rule["choices"]
    return _matches_choice(value, rule)


def _matches_choice(value, rule):
    if isinstance(value, (dict, list)):
        try:
            actual = json.dumps(value, sort_keys=True, allow_nan=False)
        except (TypeError, ValueError):
            return False
        return any(
            json.dumps(v, sort_keys=True, allow_nan=False) == actual for v in rule
        )
    return any(type(value) is type(v) and value == v for v in rule)


def check_item(item, node, rules, scope):
    """Check the configured fields and expose only current review decisions."""
    issues = []
    complete = full_review(item)
    if (
        rules.get("$full_review")
        and item.document.extensions.get("review_all") is not True
    ):
        issues.append("document requires review_all")
    fields = {key for key in rules if not key.startswith("$")}
    tracked = fields | ({"assurance"} if scope else set())
    if not complete:
        for name in sorted(tracked.difference(item.document.extended_reviewed)):
            issues.append(f"attribute excluded from review {name}")
    for name in sorted(fields):
        if name not in item.extended or not _matches(item.attribute(name), rules[name]):
            issues.append(f"invalid attribute {name}")
    rationale = item.get("rationale")
    if isinstance(rationale, str) and rationale.strip():
        node["rationale"] = rationale
    elif rules.get("$require_rationale") or "rationale" in item.extended:
        issues.append("missing or invalid rationale")
    if rules.get("$review_roles") or "approvals" in item.extended:
        approvals, errors = approval_status(item, rules.get("$review_roles", []))
        node["approvals"] = approvals
        issues.extend(errors)
    return issues
