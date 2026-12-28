# Isolette engineering check of the local do-178c profile

**Both projects fail this profile.** The ordinary scoped trace audit passed in both.
This was an automated read-only check of the Doorstop working tree and existing
host-test evidence. It confers no human approval, certification or standards assessment.

## Reproduction

Run from each of the generated `manual` and `supplemented` directories with
the paired build installed. The receipt records Isolette revision
`aa5e1c42f08e11df31e398937fa1d72150013f21`, x86_64 Linux and Rust 1.99.1.

```sh
scope=$(python -c 'import json; print(json.load(open("evidence/run.json"))["scope"])')
python -m doorstop.assurance --scope "$scope" --test-document TST
printf '%s' '{"$profile":"do-178c"}' > ../avionics.json
python -m doorstop.assurance --scope "$scope" --test-document TST --rules ../avionics.json
```

| Observed check | Manual | Supplemented |
| --- | ---: | ---: |
| Active normative items / directed edges | 17 / 12 | 27 / 21 |
| Recorded host tests passed / declared input files checked | 7 / 43 | 15 / 44 |
| Ordinary / profile exit code | 0 / 1 | 0 / 1 |
| Unassigned DAL | 17 | 27 |
| Missing verification / quality approvals | 17 / 17 | 27 / 27 |
| Requirements without a policy-qualified test | 10 | 12 |
| Total profile findings | 61 | 93 |

## Checklist and sampled paths

- **Configuration and evidence.** Recomputed all declared input, log, artifact
  and reference hashes. Checked source keywords, all test UID/name bindings
  and individual raw log results. Every review stamp matched and all authored
  links were current and in scope. Both project file inventories and contents
  stayed unchanged.
- **Below the limit.** Both projects connect TST002, TST003 and TST004 through
  SWR002 to REQ002. The SysML rule at `Regulate.sysml` lines 476–481 and the
  controller branch at `thermostat_rt_mhs_mhs_app.rs` lines 126–144 agree.
  In NORMAL mode with a valid 96 reading and limits 97–101, the direct test
  checks heat and stored command both turn on. As a negative control, the
  recorded `mutant` run commands Off there. All three tests failed, and the
  scoped audit rejected the test paths to SWR002 and REQ002.
- **Lower boundary.** Supplemented TST009 (`trace_cases::lower_keeps_off`)
  verifies SWR004 → REQ004. At 97 with limits 97–101 and previous Off, the
  inclusive deadband in SysML lines 490–498 requires retaining Off. The test
  checks precondition, output, memory and postcondition. Its log records a pass.
- **Policy and independence.** The profile retained full review, rationale and
  both roles despite attempted weaker settings. In memory only, on SWR002,
  A and D were accepted at the local classification bounds. E, a boolean and
  an unset value failed. Current synthetic records using the same label with
  different case and spaces failed the duplicate-reviewer check. Distinct
  labels passed that check. Editing rationale invalidated both approvals.

Passing host results cannot count toward profile coverage until the test
records also meet policy. Separate reviewer labels alone cannot establish
identity, authority or independence from the author. The sample supplies no
DAL assignment basis or independent decisions. Its host logs establish no
target behavior, structural coverage, tool qualification or completeness of
the declared input set. No Rust tests were rerun for this inspection.

## Remaining decisions

The project owner and qualified reviewers would need to identify the applicable
objectives and assurance level, justify the classification, establish the required
independence, review each trace and decide whether the evidence is sufficient.
Record their actual decisions against the reviewed revisions. Do not invent an
assurance level or reviewer to make a profile pass. Keep Beads ds-0uv open
until the project has an independently accepted checklist and the results are
reviewed against it.
