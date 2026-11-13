# DATA-03: visibility, radar and memory audit

Status: **local audit and both player-perspective restricted replay diagnostics completed; controlled engine validation pending**. Issue [#3](https://github.com/Na00s/hpml/issues/3). Branch `data-03-visibility-audit` builds on the local DATA-02 commit `7a1d269`. No schema-v1 approval, completed controlled scenario suite, or issue closure is claimed.

## What runs now

```bash
python3 scripts/audit_visibility.py
python3 -m unittest discover -s tests -v
```

Python tools use only the standard library. The audit command requires Lua; it fails rather than claiming success when Lua is unavailable. Unit tests skip the Lua-specific cases when missing, so a passing Python-only test suite is not equivalent to completing the audit command. The local audit was executed with Lua 5.4 on the Mac, not with Recoil on the GCP VM.

[Local evidence](../evidence/data-03/local_audit.json) records **13 actual-helper mock records** and **11 candidate fixture steps**. Every expected observation is checked, and privileged fields are mutated while available information is held fixed. The full suite currently has 83 passing tests, including DATA-01/02 checks. Python compilation and the probe's Lua syntax check pass.

## Findings in the current exporter

The Lua harness executes the real `conservativeView` from `bar_proof_common.lua` against controlled Spring API responses; it is not a Python reimplementation of that helper.

- A hidden enemy is omitted without querying its position.
- An LOS-visible enemy is included; its queue is never requested.
- Radar-only enemies are omitted. This avoids publishing exact spectator positions but loses radar observations a player might have.
- Previously seen enemies disappear without an aged last-seen record. Hidden death, temporary LOS loss and disappearance therefore have no distinct memory representation.
- Allied units pass the inclusion filter even without local LOS in the fixture. A real multi-ally scenario is needed to establish shared-vision and per-property availability.
- An unavailable position silently removes an admitted unit. The output does not distinguish that case from hidden absence.
- Two spectator health values for an admitted enemy produce two different policy inputs. **This is a conditional boundary failure**: if exact health is hidden in a real scenario, the exporter leaks it. The mock does not establish whether that health is actually hidden in this pinned game.

These findings characterize behavior. Passing regression tests for current behavior does not mean every DATA-03 requirement is satisfied. The evidence records unsupported and conditional outcomes separately from successful assertions.

The existing DATA-01 LOS and death excerpts are independent replay evidence for LOS entry/exit and delayed cleanup. They do not establish radar, allied vision or per-property player restrictions. DATA-02's checked raw excerpts remain under `evidence/data-02/gameplay_checks.json`.

## First live restricted-view result

The user ran the isolated probe on the GCP VM and downloaded its six result artifacts. Local revalidation exactly matches the saved VM validation. The replay, map and package hashes match the original pins, all three capture source fingerprints match the local reviewed source, and engine checksums pass with no reported desync. The setup manifest still says `prepared_not_executed` because it records the preparation event; completion is established by the separate validation and raw completion record.

[Capture summary](../evidence/data-03/team0_capture_summary.json) and [paired-view comparison](../evidence/data-03/team0_view_comparison.json) retain provenance and compact numeric evidence. The raw imported probe stays under ignored `output/data-03/imported-team0`. It spans **6,501 frames, 0 through 6,500**, with **101,786 exported unit occurrences**. Restricted-view playback took **170.31 seconds** on the GCP VM; this is a diagnostic cost, not full-match or parallel throughput.

The comparison matches every frame against team 0 of the hash-verified DATA-01 snapshot file. The unit sets match exactly in this interval. All **100,789 own-unit occurrences** match on every compared field, including queues. Own resources match on all 6,501 frames. Among **997 non-own unit occurrences**, **433** include health, maxHealth and paralyze in the old spectator-derived view while all three are omitted in the restricted engine view. The remaining 564 match. Capture/build progress, identity, position and LOS metadata match for the sampled non-own occurrences; both views omit enemy queues.

For example, at frame **5668**, visible enemy **24502** has health/maxHealth **3700** and paralyze **0** in the old export; the restricted engine returns nil for those three while still returning capture/build progress. Thus unit-level LOS filtering does not preserve the restricted engine's property boundary.

The [pinned GetUnitHealth implementation](https://github.com/beyond-all-reason/RecoilEngine/blob/2026.07.04/rts/Lua/LuaSyncedRead.cpp#L3899-L3923) masks that health triplet for enemy units with `hideDamage` and can scale decoy values. This explains why copying full-read properties after filtering unit visibility is insufficient. The measured discrepancy is established against restricted engine APIs; controlled active-player/UI equivalence and the full game-side health-visibility path still require review. Until resolved, do not treat these exact enemy health fields from the legacy export as approved player inputs.

No radar-only occurrences were enumerated in this interval. That does not validate radar handling or uncertainty. This one-view diagnostic does not cover the opposite perspective, multi-ally sharing, controlled hidden destruction or production normalization/history integration.

Reproduce the comparison locally:

```bash
python3 scripts/compare_visibility_views.py \
  --spectator output/data-02/full-a/bar_state_frames.jsonl \
  --probe output/data-03/imported-team0/data/data03_restricted_view.jsonl \
  --out evidence/data-03/team0_view_comparison.json
```

## Team-1 retry: radar evidence

The retry now captures **6,501 consecutive frames** with compatible engine/map/game checks. Downloaded validation matches local revalidation; input pins and capture source fingerprints match. The startup patch worked in this run. The precise cause of the original startup reset is still unproven because the failed original probe did not log actual viewer state.

[Team-1 capture](../evidence/data-03/team1_capture_summary.json) and [view comparison](../evidence/data-03/team1_view_comparison.json) show **84,859 restricted-view unit occurrences**: **83,098 own occurrences**, **607 non-own LOS occurrences** shared with the legacy export, and **1,154 restricted-only radar occurrences**. All compared fields of shared occurrences match in this perspective, and own resources match on all frames. That does not invalidate the 433 property mismatches measured in the opposite perspective.

The legacy LOS-only exporter drops every one of the 1,154 radar observations. The [radar audit](../evidence/data-03/team1_radar_audit.json) pairs them with owner-view positions at the exact same frames. All reported horizontal positions differ from privileged owner truth: offsets range **16.87–86.14 world units**, median **55.69**. These are trace measurements, not engine uncertainty bounds or values to expose to policy inputs. Raw restricted positions must be preserved rather than replaced by spectator coordinates.

All 1,154 radar records omit health, maxHealth, paralyze, capture, buildProgress and queues. Definition IDs are absent in **733** and present in **421** records, illustrating why typed identity must be handled separately from radar detection. Do not fill missing definitions or properties from owner/audit records.

Observed replay transitions include enemy 1568 entering radar at frame **5566**, then LOS at **5771**; unit 12056 changes radar to LOS at **5789**; unit 14264 changes radar to LOS at **5859** and returns to radar at **6080**. These are concrete recorded transitions. Radar loss outside detection, controlled hidden death, reacquisition/ID reuse and multi-ally visibility still need independent scenarios. No radar-to-absent transition appears in the selected interval's event list.

Reproduce the radar diagnostic:

```bash
python3 scripts/audit_radar_contacts.py \
  --probe output/data-03/imported-team1/data/data03_restricted_view.jsonl \
  --spectator output/data-02/full-a/bar_state_frames.jsonl \
  --owner-team 0 --out evidence/data-03/team1_radar_audit.json
```

The restricted engine view supplies useful evidence, but neither replay is a controlled active-player fixture. Schema v1 remains unapproved. The adapter and exact radar-coordinate preservation are implemented; controlled engine validation remains pending.

## Candidate observation contract

[Rules](../schemas/data03_visibility_rules.json) and [synthetic scenarios](../examples/data-03/visibility_scenarios.json) define a proposed contract. [The implementation](../scripts/player_observation.py) is intentionally separate from the legacy Lua exporter; it is now connected to the restricted-probe adapter, but not to training or a production exporter.

The input must come from a genuinely player-scoped adapter. A restricted-probe implementation and real-capture derivatives are now available in the [adapter report](data-03-adapter.md). It contains a match ID, perspective, frame, current contacts, explicitly available features, own resources and observed destruction events. The builder never promotes a spectator snapshot into a player observation. Labels such as `observed`, `player_engine`, `contact_id` and `observed_destroyed_contacts` are assertions by that trusted adapter, not proof of their own truth. The restricted-probe adapter now validates field payloads and resource shape; its engine-scope assumptions still need controlled certification.

Six availability reasons remain distinct: observed, hidden, unavailable, not applicable, extraction failed, and unsupported. Non-observed payloads are discarded even if an accidental value is attached. Non-own queues are suppressed conservatively. Unknown properties cannot become zero-valued training features by accident.

For radar, only player-engine position and engine uncertainty survive. True spectator coordinates, health and identity properties are suppressed before parsing their payloads. The contract rejects radar records without the required provenance label and an explicit observed-or-unavailable uncertainty status. The fixture uncertainty radii are artificial test values, not measured BAR radar accuracy. A real adapter must supply the engine's error representation or mark the case unsupported; it must not manufacture an error radius from privileged true positions. Typed contacts and stable radar-to-LOS identity association remain unresolved.

Enemy LOS memory is updated only by observed properties. Last-seen frame, per-property observed frame and age are preserved; an old health value does not become fresh when a later observation hides health. A privileged death does not erase player memory. A player-observed destruction event may erase it. Reacquisition updates the newly available fields. The candidate forgets contacts seen only on radar after radar loss, retaining any prior LOS memory separately; this is a conservative proposed policy, not an agreed requirement. Memory retention defaults to the match; a configurable contact-age TTL is implemented and recorded in derivative manifests.

Match/perspective changes require reset. Duplicate or reversed frames, future observed features and duplicate contact IDs are rejected. Rejected input cannot advance state. Returned observations do not alias internal memory. The causal history helper selects strictly earlier snapshots from one match and perspective; same-frame and future suffix records cannot enter a target's history. It is a contract helper, not the shared training loader. No production normalizer or model feature pipeline exists here to certify yet.

## Scenario coverage and expected knowledge

The synthetic sequence includes never-seen hidden enemy, LOS entry, LOS-to-radar transition, radar loss, hidden destruction, reacquisition, stale field age and player-observed death. Separate fixtures exercise allied/own queues, opaque radar-only contact IDs and each missing-value reason. Every step stores the hand-written expected contact/memory IDs beside its input.

These fixtures test software semantics. They do not move actual BAR units or create a controlled engine match. [The engine scenario plan](../examples/data-03/engine_scenario_plan.json) lists the eight required engine situations and their expected knowledge boundary. All are explicitly `not_executed` until the engine evidence exists.

For per-property review, apply the same rule to identity/team, position, health/maxHealth, paralyze, capture, buildProgress, queues, resource information, rules/status values and visibility flags: compare the player's API-visible result to the privileged audit. Do not assume unit LOS makes every attribute available. Record API nil as `api_nil` first; resolve hidden versus unavailable versus failure from source/scenario evidence.

## Experimental next engine diagnostic

An isolated [restricted-spectator probe widget](../lua/data03_visibility_probe_widget.lua) is ready for a first run. It requests `specteam <team>` and `specfullview 0`, verifies spectator/full-view/team/ally-team state every frame, and reads the engine API directly. It captures raw restricted positions, per-property API availability and resource access for audit. It never issues unit orders or reads full spectator truth to fill missing values.

The [Recoil command reference](https://recoilengine.org/docs/unsynced-commands/#specfullview) describes those viewer commands. This reference is not a substitute for validating the pinned runtime. If the read-team setup fails, the probe writes incomplete status and exits; that is an investigation result, not a passing run.

The probe starts with the known replay through frame 6,500, covering the existing combat and LOS scenes. It is **preparatory restricted-spectator evidence**, not the controlled scenario suite or a certified player-controlled view. No radius/uncertainty model is inferred from its positions; a zero radar count would not establish that radar never occurs. We must compare engine read restrictions and spectator/player equivalence, then implement the proper adapter and controlled scenes.

## Run on the GCP VM

Existing pinned assets and DATA-01 outputs remain on the VM disk. The first team-0 diagnostic has completed; use a new output directory for further runs. Transfer the prepared DATA-03 tools before running; these local changes are not on GitHub yet.

From `~/hpml` on the **Linux VM**, after installing the tools overlay:

```bash
python3 scripts/run_visibility_probe.py \
  --engine runtime/engine --assets runtime/data \
  --replay runtime/assets/bar_sample.sdfz \
  --team 0 --max-frame 6500 --out output/data-03/team-0
```

The command checks replay/map/package hashes and engine version, creates a fresh isolated directory, installs only the new probe, measures playback under a timeout, checks the engine log, and validates frame/guard/completion accounting. It refuses existing output. A failure leaves logs for inspection; use a new output directory for a corrected rerun.

A successful run creates `output/data-03/team-0/validation.json`, `engine-audit.json`, `metrics.json`, and `data/data03_restricted_view.jsonl`. Download these plus `data/probe_manifest.json` and `inputs.json` for analysis. Raw logs may contain player identifiers; keep them out of routine published reports.

Both team perspectives have now worked and been compared with the legacy export. Next build the controlled radar/multi-ally/death scenarios and agree the adapter contract. There is no need to rerun DATA-01's complete extraction first.

## Completion gate

Keep DATA-03 open until controlled engine records, expected observations, property verdicts and interventions cover every rule proposed for schema v1. Where unresolved, remove or mark affected features and get consumer agreement. Add the player-scoped adapter, validate real uncertainty/identity semantics, test consumer normalization/history causality, and retain reproducible engine manifests. The November 9 checkpoint needs an actual engine demonstration; this local suite alone does not meet it. The final ticket is due November 13.

## Team-1 startup failure and retry patch

The first team-1 attempt passed engine compatibility but stopped before any state
row with `read-team guard failed`, as shown in the user's pasted diagnostic. The
original guard did not record the actual team/full-view values, so the precise
failed condition and upstream cause are not yet established. The pinned engine's
[SpecTeam executor](https://github.com/beyond-all-reason/RecoilEngine/blob/2026.07.04/rts/Game/UnsyncedGameCommands.cpp#L1033-L1068)
changes the followed team synchronously when allowed. Startup/UI state resetting
the requested view is a hypothesis, not a proven diagnosis.

The patch reapplies the requested spectator team and restricted mode once at
frame zero, before reading state. It retains every guard, still requires capture
from frame zero, and records actual team/ally/full-view state on failure. The
validator now includes guard details in its error. A mock reproduces a team reset
between Initialize and frame zero; another refuses every team switch and must
still fail. All 48 tests pass. The subsequent `team-1-retry1` engine run completed successfully. This verifies the retry mitigation in that run, not the precise cause of the original failure. Preserve `team-1` and use `team-1-retry1`.

## Implemented derivative handoff

See [the adapter implementation and fixture preparation](data-03-adapter.md). Both captured perspectives now have property-filtered derivatives, exact radar coordinates, memory ages, own-resource/queue whitelists and independent validation. The [controlled launch suite](data-03-controlled-suite.md) is implemented; its actual engine execution and final schema approval remain pending.
