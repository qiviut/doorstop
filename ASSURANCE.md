# Traceability review

See the [Doorstop #561 checklist, policy and review guide](REVIEW.md),
[identity and outline guide](IDENTITY.md), [publishing guide](PUBLISHING.md)
and [Northstar exchange guide](BOARD.md).
Run the usual Doorstop validation first. Work in a trusted, clean, immutable checkout at the project root.
Use a complete Git clone for history. Save the commit ID, policy file, tool versions and output together.

```sh
doorstop --no-reformat
python -m doorstop.assurance > trace.json
python -m doorstop.assurance --history reqs/REQ001.yml
python -m doorstop.assurance --history-uid REQ001
python -m doorstop.assurance --diff "$(git rev-parse HEAD^)" "$(git rev-parse HEAD)"
```

The audit emits directed NetworkX node-link JSON. In Northstar open Boards and import the file.
Each edge goes from a child to its parent. Propose changes with the [board preview](BOARD.md). Authored relationships carry no verification authority.
The history command follows a single committed file across Git-detected renames. It rejects shallow clones and unknown files. Use a path to inspect a deleted item. Diff emits the full repository patch between two full commit IDs.

Exit 0 means the configured checks passed. Findings produce exit 1 and appear under graph.findings.
Treat any nonzero exit or incomplete output as a failed gate. Active normative items need a matching review stamp.
Non-derived items in child documents need parents. The audit flags missing targets, stale links,
inactive or nonnormative parents and cycles. A derived item can still have links.
Keep all parent links in the normal Doorstop links field.

## Scoped evidence

Add project-specific keys under attributes in each relevant .doorstop.yml file.

```yaml
attributes:
  reviewed: [risk, assurance]
```

Set the corresponding item attributes, substituting a real SHA-256 from the artifact.
A scope should uniquely identify the source revision, build configuration, target and measurement method.

```yaml
risk: critical
assurance:
  scope: build-42/linux-arm64/test-v3
  path: evidence/REQ001.log
  sha256: "<64 lowercase hex digits>"
```

After reviewing the updated items and links, run the gate.

```sh
printf '%s\n' '{"risk":["critical","major","minor"]}' > policy.json
python -m doorstop.assurance --rules policy.json --scope build-42/linux-arm64/test-v3 > candidate.json
```

Both options apply to every active normative item. Scope requires one repository-local regular file per record.
An absent or mismatched scope stays unknown. A matching digest establishes byte identity only.
A reviewer must still decide what was observed, whether it passed, and whether it supports the claim.
Keep expectations, measurements and decisions distinct in the evidence package.
Older saves could append a newline to long custom strings. The writer now
preserves their exact content. Check existing scope, path and test fields
against their originals before correcting and reviewing affected items.

## Named test evidence and coverage

Use the exact test document prefix and the expected scope. See the
[Isolette replay](examples/isolette/README.md) for an executable Rust example.

```sh
python -m doorstop.assurance --scope build-42/host/unit --test-document TST > trace.json
```

Add the full runner name to the reviewed declaration of each active normative test.
The SHA-256 identifies a UTF-8 JSON run record in the project.

```yaml
assurance:
  scope: build-42/host/unit
  path: evidence/run.json
  sha256: "<run record SHA-256>"
  test: "suite::module::test_lower_limit"
```

A runner adapter produces the record. Use actual digests for every input and the raw log.

```json
{
  "scope": "build-42/host/unit",
  "exit_code": 0,
  "log": {"path": "evidence/tests.log", "sha256": "<log SHA-256>"},
  "inputs": {"src/controller.rs": "<input SHA-256>", "tests/host.rs": "<input SHA-256>"},
  "tests": [
    {"item": "TST001", "name": "suite::module::test_lower_limit", "status": "passed"}
  ]
}
```

With `--scope`, the presence of `assurance.test` triggers result checks. The scope,
item UID and full test name must match. The audit checks the log and all declared
input digests. The input map must be nonempty. Each name and item can occur only
once per run. A nonzero exit, missing result, duplicate binding, skip or failure
invalidates the run. Only the exact status `passed` counts. Inspect
`artifact_status` for byte identity and `test_status` for the named outcome.

With `--test-document`, each active normative item in that document needs a
named result. Every other active normative item needs a path from a passing
test along current links through active normative items. A missing test
document also fails. Use a protected baseline as well to detect changes that
leave an alternate path intact.

The audit reads evidence without invoking a runner. Trust in the runner,
adapter, input inventory and stored record still needs independent review.
The Isolette checker additionally compares the entire selected result list
against Rust's original output. A path proves trace connectivity only. Review
whether the test exercises the claim, including its preconditions and oracle.

## Baselines

For drift checks, add `--baseline approved.json` using a separately protected, reviewed,
finding-free prior report with the same scope. This compares paths and complete item bytes, including
unconfigured attributes and whitespace. New and deleted items also fail the gate.
The comparison includes all exported node and edge fields, their directed endpoints,
graph metadata and the test document. Node and edge order may change. Repeated IDs,
duplicate links and dangling endpoints invalidate a baseline. Deltas describe
changes from the supplied baseline to the current project. For example, a baseline
with a deleted link will report that the current project adds that link.
Review intentional changes without the old baseline before approving a replacement.
Baselines include the parsed rule set and file digests of document configurations and nested
YAML includes. A missing fingerprint on a legacy report counts as drift. Regenerate it only
after independent review. Review toolchain and extension code changes separately. No tool qualification, signature verification or standards compliance is implied.

## File references and sample findings

The audit verifies every file with a stored `references[].sha` against its SHA-256 digest.
When a document enables `extensions.item_sha_required`, an absent digest also fails the audit.
A keyword in a hashed reference must resolve to one UTF-8 source line using
Doorstop's keyword boundaries. A unique match adds a one-based `line` to
the exported reference. The audit retains path, type, keyword, stored SHA-256 and
legacy `ref` when declared. It leaves unhashed optional references unresolved.
These checks apply to active normative items even without `--scope`. A matching file alone
does not establish the build, target or outcome. Use scoped evidence for those claims.

The bundled project contains demonstration records and exercises failure cases.
The six findings below are expected for this revision. Keep actual product requirements
in a separate project so fixture findings cannot obscure failures in the product.

| Item | Evidence | Decision for the reviewer |
| --- | --- | --- |
| EXT001 and EXT002 | Both records exercise the file validator. Each declares a parent document and lacks a parent link. | Decide whether each record is a requirement or only a test fixture before assigning trace links. |
| EXT002 | The stored digest matches the bytes `1111` followed by LF. The committed file contains `0000` followed by LF. | Keep the mismatch for negative testing. The validator checks the existing file without rewriting it. |
| TUT003 | The blank item has no parent. The CLI integration suite uses it for remove, link and unlink tests. | Preserve test coverage if moving it to a dedicated fixture project. |
| TUT017 and HLT001 | Both the review stamp and HLT001's parent stamp match TUT017 at GitHub revision `65cf62e7`. Later edits include code examples and math formatting. | Review the text diff, then check the effect on the dependent test before renewing either stamp. |

Use `python -m doorstop.assurance --history reqs/tutorial/TUT017.yml` to inspect those changes.
The original and converted commit IDs differ. The short revision above refers to this repository's SHA-256 history.
