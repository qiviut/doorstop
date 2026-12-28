# Isolette heat control

This example traces seven host-side Rust tests to the [Manage Heat Source
component][model430-457] in Loonwerks INSPECTA-models at
`aa5e1c42f08e11df31e398937fa1d72150013f21`. The Doorstop IDs are local to
this example. Links point from each child to its parent.

| Test → software requirement → requirement | Upstream GUMBO clause | Rust implementation | Manual test and expected command |
| --- | --- | --- | --- |
| TST001 → SWR001 → REQ001 | [REQ_MHS_1][model451-457] | [Initialize][app28-49] | [Initialization][tests15-34] sets output and stored command to off |
| TST002 → SWR002 → REQ002 | [REQ_MHS_2][model476-481] | [Below lower limit][app126-131] | [Direct assertions][direct12-41] after initialization, NORMAL at 96 turns on |
| TST003 → SWR002 → REQ002 | [REQ_MHS_2][model476-481] | [Below lower limit][app126-131] | [GUMBOX and assertions][tests59-115], NORMAL at 96 changes off to on |
| TST004 → SWR002 → REQ002 | [REQ_MHS_2][model476-481] | [Below lower limit][app126-131] | [Alternate harness][tests36-57], NORMAL at 96 changes off to on |
| TST005 → SWR003 → REQ003 | [REQ_MHS_3][model483-488] | [Above upper limit][app122-125] | [GUMBOX and assertions][tests118-172], NORMAL at 102 changes on to off |
| TST006 → SWR004 → REQ004 | [REQ_MHS_4][model490-498] | [Keep prior command][app110-133] | [GUMBOX and assertions][tests174-230], NORMAL at 98 stays on |
| TST007 → SWR005 → REQ005 | [REQ_MHS_5][model500-504] | [Failed mode][app135-139] | [GUMBOX and assertions][tests232-285], FAILED at 98 changes on to off |

## What a pass establishes

All six compute tests use valid readings and limits 97 and 101. They check
that the [stored command matches the output][app142-144] as [required by
the model][model460-466]. TST002–004 exercise the same input and prior state
through three test paths.

The [GUMBOX precondition][oracle67-111] holds because 97 ≤ 101. With [the
upstream flag disabled][tests3-11], TST003 and TST005–007 can silently skip
computation and assertions if that precondition fails. TST004 requires the
[alternate harness][harness167-204] to return `Passed`. The [oracle][oracle148-295]
checks each case as an implication, so only the case whose condition holds
provides evidence for that input.

TST001 exercises initialization only. The separate [INIT compute case][model470-474]
and its [Rust branch][app115-119] remain untested by this selection. TST006
leaves both inclusive boundaries, equal limits and an earlier off command
untested. The manual test run does not establish exhaustive coverage, formal
verification, target timing or physical heater behavior.

[model430-457]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/sysml/Regulate.sysml#L430-L457
[model451-457]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/sysml/Regulate.sysml#L451-L457
[app28-49]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/component/thermostat_rt_mhs_mhs_app.rs#L28-L49
[tests15-34]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/test/manual_GUMBOX_unit_tests.rs#L15-L34
[model476-481]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/sysml/Regulate.sysml#L476-L481
[app126-131]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/component/thermostat_rt_mhs_mhs_app.rs#L126-L131
[direct12-41]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/test/manual_unit_tests.rs#L12-L41
[tests59-115]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/test/manual_GUMBOX_unit_tests.rs#L59-L115
[tests36-57]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/test/manual_GUMBOX_unit_tests.rs#L36-L57
[model483-488]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/sysml/Regulate.sysml#L483-L488
[app122-125]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/component/thermostat_rt_mhs_mhs_app.rs#L122-L125
[tests118-172]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/test/manual_GUMBOX_unit_tests.rs#L118-L172
[model490-498]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/sysml/Regulate.sysml#L490-L498
[app110-133]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/component/thermostat_rt_mhs_mhs_app.rs#L110-L133
[tests174-230]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/test/manual_GUMBOX_unit_tests.rs#L174-L230
[model500-504]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/sysml/Regulate.sysml#L500-L504
[app135-139]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/component/thermostat_rt_mhs_mhs_app.rs#L135-L139
[tests232-285]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/test/manual_GUMBOX_unit_tests.rs#L232-L285
[app142-144]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/component/thermostat_rt_mhs_mhs_app.rs#L142-L144
[model460-466]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/sysml/Regulate.sysml#L460-L466
[oracle67-111]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/bridge/thermostat_rt_mhs_mhs_GUMBOX.rs#L67-L111
[tests3-11]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/test/manual_GUMBOX_unit_tests.rs#L3-L11
[harness167-204]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/test/util/cb_apis.rs#L167-L204
[oracle148-295]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/bridge/thermostat_rt_mhs_mhs_GUMBOX.rs#L148-L295
[model470-474]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/sysml/Regulate.sysml#L470-L474
[app115-119]: https://github.com/loonwerks/INSPECTA-models/blob/aa5e1c42f08e11df31e398937fa1d72150013f21/isolette/hamr/microkit/crates/thermostat_rt_mhs_mhs/src/component/thermostat_rt_mhs_mhs_app.rs#L115-L119

## Supplemental host cases

The `--supplement` run copies [trace_cases.rs](trace_cases.rs) into the copied
crate and registers it as a test-only module. The controller is unchanged.
Initialization and the INIT compute case have separate model anchors and UIDs.

| Test | Trace | Stimulus and expected output |
| --- | --- | --- |
| TST008 | SWR006 → REQ006, [compute REQ_MHS_1][model470-474] | INIT at 98 with prior command seeded on must switch off |
| TST009, TST010 | SWR004 → REQ004 | At 97, retain off and on respectively |
| TST011, TST012 | SWR004 → REQ004 | At 101, retain off and on respectively |
| TST013, TST014 | SWR004 → REQ004 | At 98 with both limits 98, retain off and on respectively |
| TST015 | SWR004 → REQ004 | At 98 within 97 and 101, retain off |

The extra cases assert the precondition, set and check the prior state, clear
the initializer's output, call the actual compute function and compare both
the output and saved state with the expected value and the GUMBOX postcondition.
The prior state is injected through the host API. These are single-step cases.
