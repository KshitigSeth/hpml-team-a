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

## Controlled engine suite implemented

The [controlled-suite guide](data-03-controlled-suite.md) provides the GCP command, expected artifacts and remaining review gates. The launcher now prepares isolated start scripts, an opt-in deterministic dependency overlay, eleven visibility checkpoints and matched restricted-spectator/actual-player runs. The allied-vision control is at frame 900; the ally-only intervention is at 990. Packaging inherits parent BAR mod options and activates mutations only through the explicit sandbox flag.

All **83 local tests** pass, including synthetic evidence rejection, generated Lua checks, deterministic packaging and failure-bundle preservation. The first controlled GCP attempt exposed a synced/unsynced API initialization error; see the [repair notes](data-03-controlled-suite.md). Both original replay derivatives rebuild to identical hashes after adding the separate actual-player adapter mode. These checks do not establish that the controlled overlay launches or its physical sensor transitions work in the engine.

DATA-03 remains open pending the GCP runs, human/UI and identity-policy review, additional scenarios for any broader schema claims, and consumer contract/integration approval. The production derivative CLI still accepts only the pinned replay capture boundary; sandbox evidence uses its own explicit validator.
