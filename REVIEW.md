# Review workflow and scope

Use this feature with the paired versions of Doorstop and Doorstop Edit. The
[trace audit](ASSURANCE.md) is read-only. Run it at the root of a trusted,
complete checkout. Keep an independent copy of each accepted baseline.

## Start with the complete review stamp

Projects created by this fork's `doorstop create` enable `review_all` on the
root and inherit it on new managed documents. To adopt it in an existing
project, add the following key to the existing extensions mapping of each
document. Keep other settings and includes. Migrate historical IDs separately
using the [identity guide](IDENTITY.md).

```yaml
extensions:
  review_all: true
```

This changes which content is reviewed. Expect old approvals and dependent
links to need inspection. Review parents first, compare the actual changes,
then clear only the links whose dependencies have been checked. Review the
consumer after checking its accepted link versions. Validation alone cannot
grant a full review. Retain the previous baseline for the migration record.

The `v2-` stamp covers UID, text, header, level, flags, native references,
every custom field including nested keys and types, and the accepted links.
The stamp used by direct consumers omits the parent's own links. A change
therefore propagates to the affected direct links without requiring a blanket
renewal throughout the tree. Old documents retain the legacy selected-field
algorithm until configured. Using `rationale` or `link_attributes` also activates
the complete stamp on that item. The two decision fields `reviewed` and
`approvals` are excluded to avoid self-reference. A protected graph baseline
still checks all file bytes, configuration and policy changes.

## Record what a relationship means

Use native `links` for every parent, including secondary parents in other
documents. A document still has one primary position in the outline.
Use `find_child_links(full=True)` to include links outside that hierarchy.
The following extra fields describe an item with two existing parent links.

```yaml
rationale: Exercise the low-temperature command and its stored output.
link_attributes:
  SWR002:
    role: verifies
    include_text: true
    enabled_by: host/unit/42
  REQ002:
    role: references
```

The keys identify linked parents. Aliases for the same UID cannot occur
twice. A condition is an exact audit scope, never executable code. It limits
verification coverage, without hiding the relationship or changing selected
quotations. A link without a role keeps its original trace semantics. When
roles are specified, a test contributes via `verifies`, and intermediate
items via `implements`, `refines` or `satisfies`. Informational roles remain
visible. See [quotation and publishing](PUBLISHING.md) and
[reviewed board exchange](BOARD.md).

## Control evidence and decisions

Save a policy as UTF-8 JSON. This example accepts inclusive limits and
requires a nonblank rationale and distinct reviewers.

```json
{
  "$full_review": true,
  "$require_rationale": true,
  "$review_roles": ["verification", "quality"],
  "risk": ["critical", "major", "minor"],
  "latency_ms": {"type": "number", "min": 0, "max": 20},
  "owner": {"type": "string", "min_length": 1}
}
```

All listed fields are required on active normative items. Each rule is
a nonempty list of exact alternatives or a typed object. Types are
`boolean`, `integer`, `number`, and `string`. Numeric limits are inclusive.
`min_length` counts characters after trimming spaces. Use `choices` to
restrict a typed field. Booleans are distinct from numbers. Invalid rules
fail the command. Use the same policy for export, baseline checks and board
import.

Each actual reviewer records their own decision after reviewing the item
and resolving suspect links. Substitute the real UID, identity, role and
minutes. The optional `--date YYYY-MM-DD` defaults to today.

```sh
python -m doorstop.approve SWR002 --reviewer "$REVIEWER" --role verification --minutes 20
python -m doorstop.assurance --scope host/unit/42 --test-document TST --rules policy.json > reviewed.json
```

An approval records reviewer, role, calendar date, positive minutes and a
content revision. Older records remain in the item. Only matching decisions
count, with one person per decision on the same revision. The names are
self-declared. Use identity controls and protected version history to
authenticate reviewers and establish independence. The tool cannot establish
that a human actually examined the evidence or held the stated role.

Approval writers share a project lock. The command checks the item,
its direct parents and the effective configuration again before saving.
Reload and inspect the diff if an approval is rejected as stale. Keep other
editors and automated writers out of the checkout until the write finishes.
If interrupted, inspect the working copy and confirm no writer remains
before removing a leftover `.doorstop-approve.lock`.

## Exercise standards-oriented project policies

The following are local engineering controls chosen for regression testing.
They are not normative interpretations, tool qualification or approval by
a certification authority. An authorized reviewer must establish the
applicable edition, assurance level, objectives and independence criteria
for a particular project. No classification has been assigned to Isolette.

| Policy | Required local field and values | Distinct review roles |
| --- | --- | --- |
| `{"$profile":"do-178c"}` | `dal` A, B, C or D | verification and quality |
| `{"$profile":"iso-26262"}` | `asil` A, B, C or D | verification and safety |

Each requires `--scope` and `--test-document`, complete review mode, nonempty
rationale, declared file digests, at least one active normative requirement,
a current direct requirement link from every test, passing named results and
applicable paths to every active normative requirement. Legacy free-form
references need migration to hashed file references. Project rules can add
roles and constraints. They cannot lower these profile minima.

Run the following from the core checkout. Both test plans use simulated
decisions in temporary directories. The tests exercise missing and duplicate
reviewers, stale results, out-of-scope links, missing inputs, absent
requirements, and invalid classifications.

```sh
pytest -q doorstop/core/tests/test_profiles.py doorstop/core/tests/test_reviews.py doorstop/core/tests/test_verification.py
```

## Doorstop #561 tracking

The [upstream checklist](https://github.com/doorstop-dev/doorstop/issues/561)
is tracked in this repository's Beads backlog and the paired editor backlog.

| Capability | Beads | Entry point or evidence |
| --- | --- | --- |
| Multiple parents | ds-jvg | Full child lookup and cross-document regression |
| Single-item history | ds-9lp | `python -m doorstop.assurance --history-uid SWR002` |
| Published differences | ds-4ru | `python -m doorstop.publish_diff BASE HEAD review.html` |
| Review content | ds-skk, ds-4qa | Full review stamps and explicit acceptance |
| Attribute limits | ds-uvs | Typed JSON policy |
| Standards-oriented tests | ds-vw7, ds-xcf, ds-0uv | Two regression profiles and separate independent review |
| Include linked text | ds-vvb | `doorstop publish` with `--include-linked-text` |
| Per-link attributes | ds-94g | Parent UID mapping above |
| Complete document outline | ds-m0b | `python -m doorstop.outline` |
| Reviewer records | ds-7u0, ds-0yv | `python -m doorstop.approve` |
| Scale | ds-q01, ds-ed3 | `python examples/benchmark.py --pairs 10000` |
| Graphical review | ds-cr2, ds-edit-qs3 | View → Trace board and Preview board changes |
| Retired identities | ds-w25 | `python -m doorstop.identities check` |
| Source revision on publications | ds-hg2 | `doorstop publish` with `--git-hash` |
| Normative rationale | ds-q6s | `$require_rationale` and both profiles |

The benchmark uses two documents with one unique verifying child per parent.
It generates 20,000 YAML files, disables rewriting and automatic review,
then loads, validates, audits and publishes Markdown. It checks the inventory
and published endpoints. Run the following to include an inventory, complete
review stamps, a rationale policy and typed verification links.

```sh
python examples/benchmark.py --pairs 10000 --managed
```

The following elapsed times in seconds were observed on Linux with Python
3.11.18. Each run used a fresh temporary project.

| 20,000 items and 10,000 links | Load | Validate | Audit | Publish Markdown |
| --- | ---: | ---: | ---: | ---: |
| Legacy project | 5.65 | 1.85 | 2.63 | 3.41 |
| Managed project | 10.96 | 4.00 | 4.27 | 4.58 |

These runs exclude fixture generation, individual ID allocation, approvals
and test execution. The last three operations use the loaded tree. Real
evidence size, templates, storage, review policy and graph density can change
the results.

## Decisions that require reviewers

The [Isolette engineering checklist](examples/isolette/PROFILE_REVIEW.md)
documents the scope and results of automated review. Its classification
and independent acceptance remain open in ds-0uv. The six
[demonstration findings](ASSURANCE.md#file-references-and-sample-findings)
await the fixture owners in ds-xt2. Neither set is a record of human approval.
