# Replay the Isolette heat controller

[INSPECTA-models](https://github.com/loonwerks/INSPECTA-models/tree/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette)
provides the SysML model, Rust implementation, GUMBOX oracle and manual tests.
[Scope and mappings](SCOPE.md) explains which claims each test exercises.
This example supplies the Doorstop requirements, links, adapter, Cargo lockfile
and supplemental cases. Local rationales explain each exercise. New replays use
a persistent ID inventory, full review stamps and scoped parent links with
`implements` or `verifies` roles. The test links also select the software text for
publication. The example generates review stamps for exercising the workflow.
**No human sign-off or certification is implied.**

| Project | Inputs and expected result | Items | Links | Audit |
| --- | --- | ---: | ---: | ---: |
| manual | Seven upstream tests pass | 17 | 12 | 0 |
| supplemented | The seven manual and eight supplemental tests pass | 27 | 21 | 0 |
| mutant | Off replaces On below the lower limit. All three REQ_MHS_2 tests fail | 17 | 12 | 1 |

## Build three new projects

Use the installed fork, a Python environment containing its CLI, Git, Cargo and
rustc. The recorded host was x86_64-unknown-linux-gnu with Rust 1.99.1.
Review the pinned sources before building. The script enables RUSTC_BOOTSTRAP=1
for the child Cargo process as in the upstream host workflow. It runs serially
because the test API shares mutable state. Cargo may need network access for
locked dependencies. With a populated cache, set CARGO_NET_OFFLINE=true.

From this directory run the following in a shell. Each output directory must
be new and outside existing Doorstop projects.

```sh
work=$(mktemp -d)
git clone --filter=blob:none --no-checkout https://github.com/loonwerks/INSPECTA-models.git "$work/model"
export CARGO_TARGET_DIR="$work/target"
python replay.py "$work/model" "$work/manual"
python replay.py --supplement "$work/model" "$work/supplemented"
python replay.py --seed-error "$work/model" "$work/mutant"
```

The last command should exit 1. Run the following check to distinguish the
expected failure from a broken build. With an existing evidence archive, set
`work` to the directory containing the three projects and skip the build.

```sh
python check.py "$work"
```

The adapter reads Git blobs at the pinned revision and copies the upstream
license, model and three crates. Every run keeps a SHA-256 inventory of those
inputs and the lockfile, native stdout in `evidence/libtest.log`, a scoped run
record in `evidence/run.json` and the directed graph in `report.json`.
`check.py` independently reparses the selected log rows and verifies every
test → software requirement → model link. Its temporary copies challenge
scope, source and log drift, reassignment of an identically named test from
another module and deletion of the only test for REQ003. It checks the failed
run even though the copied source, log and result digests have been refreshed.

The [engineering checklist](PROFILE_REVIEW.md) records a separate, automated
review of the aviation policy. On each clean project `check.py` also expects
both local profiles to reject the records for missing classifications,
independent decisions and qualifying test paths. It checks the exact findings
for every item. This is a negative control, not a product classification.

## Reopen the graphs and exercise the editor

The following checks are independent. Each operates on a temporary copy.

```sh
python check.py "$work" --northstar /path/to/Northstar
python editor_smoke.py "$work/manual"
node board_smoke.mjs /path/to/Northstar "$work/manual"
```

Northstar needs its built `dist` modules and Node 24.2 or newer. The validation
used revision `96053daa61b64317ad15425fb9f806b8fe9096d0`. The script imports
each clean graph, serializes a board, reopens it, exports NetworkX JSON and
compares every field while ignoring node and edge order. It deletes one edge
on the board and requires rejection of the resulting export. To retain both
exports next to the source report, run the following on a disposable project.
This writes `northstar.json` and `deleted-edge.json`.

```sh
node roundtrip.mjs /path/to/Northstar "$work/manual/report.json"
```

The editor check requires the paired Doorstop Edit fork and a working Qt
offscreen backend. It clicks through the REQ002 branch and both same-named
tests, checks source anchors and evidence, then edits only SWR002. The audit
must flag SWR002 for review, the three dependent test links as suspect and
the loss of passing traces for SWR002 and REQ002.

The board smoke test uses Northstar's own commands to change SWR002 text
and add a second TST002 parent. It previews both portable and native exports,
applies the native proposal in a temporary copy and checks the expected review
and link findings. See the [board guide](../../BOARD.md) for the exchange format.

The run excludes eight other upstream tests. It does not execute a seL4
target, regenerate code from SysML, prove the controller or verify hardware.
Keep baselines and evidence under independent review and change control.
