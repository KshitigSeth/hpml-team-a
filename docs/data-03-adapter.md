# DATA-03 restricted-view adapter

Implemented November 6, 2026 on `data-03-visibility-audit`. This creates candidate player-observation derivatives from the two validated restricted engine captures. It does not rewrite the historical DATA-01 export, approve schema v1, or claim that controlled engine scenarios have passed.

## What is implemented

[restricted_view_adapter.py](../scripts/restricted_view_adapter.py) reads only `restricted_probe` rows with the expected team, ally-team, spectator and full-view guards. The CLI validates the capture, pins the audited engine/game version and checks that the source hash stays unchanged during conversion. A full-view `state` row is rejected.

Each unit property has an explicit observed/hidden/unavailable/not-applicable/extraction-failed/unsupported status. For LOS enemies where the restricted API masks the health triplet, health, maximum health and paralysis stay hidden even if an accidental privileged payload is attached. Available fields retain the engine values; unsupported alive status is not invented from health or list membership.

Radar coordinates are copied exactly from the restricted API. Their error bound is explicitly **unavailable**, since the source did not export a radius or covariance. No field is filled from full-view coordinates, observed truth offsets, or hidden enemy properties. Typed-radar definitions are conservatively suppressed pending review, even where the engine exposed them; this is intentional information reduction, not a claim that the definitions are always hidden.

Only the viewing team's known metal/energy fields enter resources. Own queues normalize `{}` to `[]` and retain a whitelist of command fields and option flags. Non-own queues are suppressed before reading payloads. The source's 16-entry queue cap still applies; hitting the cap does not prove the queue is complete.

Raw engine IDs do not enter contact tokens. Opaque IDs are assigned deterministically within a match/perspective. Continuous typed tracking preserves the token; a detection gap starts a new token, and an untyped radar blip cannot inherit a prior LOS identity. This avoids falsely reconnecting an old contact after unobserved ID reuse. It can leave stale unmatched memory records after reacquisition; a validated identity-binding policy remains future work. Explicit alliance membership is required; the two real runs use the known duel mapping. Multi-ally semantics are tested locally but not yet engine-certified.

Memory stores only previously observed enemy LOS properties and carries contact and property ages. A hidden death, disappearance, attached audit event, or negative health does not synthesize a player-observed death. This probe has no observed-destruction event channel, so no such events are generated. An optional `--memory-max-age-frames` expires old contacts by time, not by asserting death; the default keeps memory for the match. TTL is based on the last LOS contact, not each individual property's age. Earlier health can remain stale while later LOS hides it; its own age remains explicit.

The existing candidate history helper selects strictly earlier frames and rejects cross-match/perspective histories. No model normalizer or shared training-loader integration is claimed here.

## Real-capture execution

Both sources were converted in full, locally, with no GCP run required:

- Team 0: **6,501 frames**, **101,786 current contacts**, **433 masked health/maxHealth/paralyze occurrences**. Derivative: 107,802,013 bytes.
- Team 1: **6,501 frames**, **84,859 current contacts**, including **1,154 radar observations** whose positions are preserved exactly. Derivative: 83,822,826 bytes.

Together these are **13,002 frames / 186,645 current contact occurrences**, not unique units or independent decisions. Memory records are separately counted: 2,039 for team 0 and 1,477 for team 1. The bytes above describe the verbose candidate format; this is not a storage-format benchmark.

Evidence:

- [Team-0 adapter summary](../evidence/data-03/team0_adapter_summary.json) and [independent validation](../evidence/data-03/team0_adapter_validation.json).
- [Team-1 adapter summary](../evidence/data-03/team1_adapter_summary.json) and [independent validation](../evidence/data-03/team1_adapter_validation.json).
- [Candidate rules](../schemas/data03_visibility_rules.json).

The normalized JSONL files stay under ignored `output/data-03/player-observations/`. Summary examples are policy-only projections; raw owner-view comparisons remain separate audit artifacts. No large dataset, asset, or credential is included in this change.

The independent checker compares source frame/perspective, observed health values, hidden triplet masks, exact radar position multisets, own resources, queue suppression, timestamps and memory ages. Deliberately restoring hidden maxHealth or substituting a radar position fails tests. A passing checker validates these derivatives against these restricted captures, not the entire human information boundary.

## Reproduce

Use new output and summary paths; the writer refuses overwrite. Errors leave an identifiable `.partial` file for inspection. Publication checks the source hash and uses a no-overwrite link on the same filesystem.

```bash
python3 scripts/build_player_observations.py \
  --probe output/data-03/imported-team0/data/data03_restricted_view.jsonl \
  --out output/data-03/reproduce/team0.jsonl \
  --summary output/data-03/reproduce/team0-summary.json \
  --match-id d2b6b16a453a0b1db4c263d5aa0bc683 --allied-team 0

python3 scripts/build_player_observations.py \
  --probe output/data-03/imported-team1/data/data03_restricted_view.jsonl \
  --out output/data-03/reproduce/team1.jsonl \
  --summary output/data-03/reproduce/team1-summary.json \
  --match-id d2b6b16a453a0b1db4c263d5aa0bc683 --allied-team 1

python3 scripts/validate_player_observations.py \
  --probe output/data-03/imported-team1/data/data03_restricted_view.jsonl \
  --observations output/data-03/reproduce/team1.jsonl \
  --out output/data-03/reproduce/team1-validation.json

python3 -m unittest discover -s tests -v
python3 scripts/audit_visibility.py
```

Optional TTL changes the derivative and must be recorded in experiment manifests. Different alliance membership must come from match setup, not guessed from contact ownership. Do not run this writer on the old spectator export.

## Controlled engine fixture prepared

[The controller](../lua/data03/controlled_scenarios.lua) schedules artificial interventions: LOS entry at 90, hidden-health change at 150, LOS-to-radar at 210, radar exit at 330, reacquisition at 450, hiding at 570, outside-vision destruction at 690, a new enemy at 810 and allied-only vision at 930. It disables ordinary starting-unit sensors/firing, uses passive radar observers, retains starting commanders to reduce accidental victory termination, and logs privileged expectations separately.

[The synced gadget](../lua/data03/controlled_visibility_gadget.lua) is disabled without explicit `data03fixture=1`, refuses replay mutation, requires three teams with the intended alliance, and checks map dimensions. The new units and interventions are artificial test data, never training demonstrations. The sandbox assumes no AI is issuing competing orders.

Build the dependency overlay with a fresh destination:

```bash
python3 scripts/package_controlled_visibility.py \
  --out output/data-03/controlled-fixture/rebuild-visibility-0.1.sdz
```

This bundles only our code, a disabled-by-default mod option, and a dependency on the pinned BAR package. No game/map binaries are bundled. The fixture probe permits the opted-in non-replay sandbox; the ordinary replay probe remains separate. A locally generated archive is ready under `output/data-03/controlled-fixture/bar-data03-visibility-0.1-reviewed.sdz`.

**Still pending:** launch/startscript integration, confirmation that the dependency loader finds both gadgets, actual terrain/sensor calibration and engine execution. The schedule harness verifies calls and positions, not physical LOS/radar outcomes. The overlay has not been launched, so it must not be reported as a completed controlled fixture. The adapter currently rejects unaudited overlay game versions; don't bypass that gate before its semantics and manifest are reviewed.

Expected roles are team 0 as observer, team 1 as enemy, team 2 allied with team 0. A future launch must use a new isolated non-replay game, no competing AIs, the pinned map/assets, selected restricted observer configuration, and an adequate end-frame limit. Confirm engine visibility after settling rather than assuming the terrain permits each expected state. Sensor units and command behavior should be checked against the pinned engine version before any result is accepted. API references used for the draft are the [Recoil Lua API](https://recoilengine.org/docs/lua-api/); the live pinned run remains decisive.

## Validation and remaining gate

All **68 local tests** pass, including the original DATA-01/02 suites. Both real derivatives have independent source checks. The audit command passes with the actual Lua helper, and Lua syntax checks pass for the fixture controller/gadget.

DATA-03 remains open until the controlled launch works, real property/radar/death/allied transitions are verified, active-player equivalence is reviewed, and consuming teams agree the versioned contract. No GitHub publication or issue closure is performed. The GCP VM can remain stopped while this local work is reviewed.
