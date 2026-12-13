# DATA-03 player observation schema v1

The wire version is **`data03-observation-v1`**. It describes what one acting player can know at a given game frame. This freeze specifies the record that Team A will emit and Team B will read. Producer and consumer readiness require the capture and integration checks in the implementation plan. Publish a new schema version for incompatible changes. [Machine-readable schema](../schemas/data03_observation_v1.schema.json) · [Example JSONL](../examples/data-03/observation-v1.jsonl) · [Implementation plan](data-02-03-completion-plan.md)

## Coverage and status

| Part | What v1 specifies | What the evidence establishes |
|---|---|---|
| Contacts, own resources, and memory | Adopt candidate 0.3's conservative player-view rules. | Candidate 0.3 passed the matched visibility fixtures and the restricted replay derivative check. |
| Own-factory state | Add a separate factory queue, count, active-build flag, progress, and stunned state. | The controlled own-factory fixture measured idle, active, blocked, exact-cap, and over-cap cases. The regular producer still needs to emit these fields. |
| Commander announcements | Add the player-visible enemy commander destruction cue as a timestamped global event. | The rendered HUD showed this cue outside line of sight and radar. The regular producer still needs to capture delivery and validate frame alignment and replay/live behavior. |
| Model consumption | Route v1 explicitly and preserve masks, frame, and perspective through feature construction and history. | The tested Team B encoder reads the legacy representation. The v1 JSONL examples are synthetic integration fixtures, and the real v1 consumer check remains open. |

The initial evidence covers the pinned Recoil `2026.07.04` and BAR `test-31368-8379d65` paths. Validate additional versions and capture paths before claiming the same availability. The evidence archive and original observations remain available under their recorded versions. [Field and UI evidence](data-02-03-contract-review.md)

## Record and time

Use UTF-8 JSON Lines with one object per sampled viewpoint and frame. Each frame record has the following required keys. JSON numbers must be finite. Array ordering is meaningful for queues, and chronological ordering is meaningful for frames. Object key order carries no meaning.

| Key | Meaning |
|---|---|
| `schema_version` | Exactly `data03-observation-v1`. Dispatch by this string before decoding. |
| `match_id`, `view_team` | Recording identity and the acting team for this perspective. Together they scope contacts, resources, and frame history. |
| `frame`, `phase` | Nonnegative simulation frame and `GameFrame`. The pinned capture samples at the engine's `GameFrame` boundary before that frame's main update. Simulation frames are nominally 30 per second. |
| `contacts` | Contacts available at the current frame, each with an opaque `contact_id`, `relation`, `visibility`, `position_source`, `features`, and `factory`. |
| `resources` | One availability record for the acting team's `metal` and `energy`. |
| `memory` | Previously observed enemy LOS properties with their original observation frames and ages. |
| `observed_destroyed_contacts` | Reserved empty array in v1. This producer contract has no verified event that associates destruction with a particular contact token. |
| `announcements` | Availability and deliveries for the separate player-visible notification channel. |

The record frame identifies the observation cutoff. An order at frame `F` can use observations at frames `< F`, including the normal `F - 1` join. Preserve that rule when sampling at a different cadence. Keep source observation timestamps through sampling and normalization. Synthetic fixture records may cover only a few selected frames. Production release metadata records coverage and any explicit resets.

## Availability and timestamps

An observed field has `status`, `value`, and `observed_frame`. An unobserved field has only `status`. A producer and consumer must preserve the difference between an observed `0`, an observed `false`, an observed `[]`, and a field with no available value. Bare `null`, missing required keys, and numeric sentinels are invalid encodings for these fields.

| Status | Interpretation |
|---|---|
| `observed` | A value was available at the specified player-scoped observation frame. |
| `hidden` | The visibility policy suppresses this property in the given state. |
| `unavailable` | The scoped read yielded no reliable value for this observation. |
| `not_applicable` | The feature is outside the policy scope for this contact or state. |
| `extraction_failed` | An expected extraction failed or returned inconsistent evidence. |
| `unsupported` | The source or producer does not implement the channel or property. |

For fresh per-frame samples, `observed_frame` equals the record frame. For all carried values, `observed_frame` must be no later than the containing frame. Missing values stay masked through normalization. Fit normalization and category statistics on training matches only, using observed values in the applicable field. Never backfill a hidden value from later observations, other teams' records, or audit evidence.

## Contacts, resources, and memory

- **Line of sight.** `relation` is `own`, `allied`, or `enemy`. Include only properties returned and approved for the scoped player view. `defID` is a positive match-scoped engine definition ID. `teamID` is an engine team number. `position` is `[x, y, z]` in engine world units with `position_source: "player_engine"`. `health`, `maxHealth`, and `paralyze` are engine values. Mask the enemy health triplet when the scoped API masks it. `capture` and `buildProgress` are fractions from 0 to 1. `position_uncertainty` is `not_applicable` for LOS. `alive` is `unsupported`.
- **Radar only.** `relation` is `unknown`. Keep exactly the engine-reported radar position and mark the uncertainty bound `unavailable` on the pinned path. Mask all other contact properties and the factory block. Allocate a fresh opaque token across LOS/radar transitions and detection gaps. A token may persist within one continuously observed detection state. The engine's typed flag and raw team ID must never link a radar blip to a known contact.
- **Generic queue.** Include the ordered prefix of up to 16 generic commands for own units. Allied and enemy LOS generic queues are `not_applicable`. A command has integer `id`, numeric `params`, whitelisted `options`, and optional engine `tag`. Keep the order and original parameters. A negative build ID is the negated engine definition ID. A generic queue capped at 16 carries no total count in v1.
- **Resources.** The acting team's metal and energy blocks each carry `current`, `storage`, `pull`, `income`, `expense`, `share`, `sent`, `received`, and `excess`. Preserve the engine quantities and share fraction. Resource accounting and frame sampling have different cadences. `observed_frame` gives the sample time even when the engine reuses values from its previous accounting update. Allied and enemy economy fields are outside the v1 model input.
- **Memory.** Store only earlier observed enemy LOS properties. `last_seen_frame` is the last LOS frame for that token. `age_frames` equals the containing frame minus `last_seen_frame`. Each remembered feature also has its own `observed_frame` and `age_frames`, since different properties may have last been observed at different times. A freshly visible contact and its last-seen record must not appear together under the same token. If a run sets a memory age limit, record its value with the preprocessing configuration. Expiry, disappearance, and announcements do not assert contact death.

`contact_id`, engine unit instance ID, and definition ID have different jobs. `contact_id` is an opaque observation token scoped to the match, perspective, and episode. It is neither the action recipient pointer nor the unit type. Use the separate scoped action alignment to map recipient and target references where that mapping is permitted and available. Resolve observed definition IDs and negative build IDs through the published per-match table. Keep unresolved targets and definitions explicit. [Unit-ID lookup and handoff](data-02-03-implementation.md#match-scoped-unit-ids)

## Own-factory state

`contacts[].factory` is an availability record. When observed, its value is an object containing five individually masked fields sampled at the same `GameFrame`. It applies only to an owned factory. Known own non-factories and non-own LOS contacts carry `not_applicable`. Radar contacts carry `hidden`. Use `unsupported` for an own factory when the capture path never collected factory data. If applicability is uncertain because the required definition or engine result is unavailable, preserve that uncertainty.

| Field | Observed value and source |
|---|---|
| `queue` | Ordered prefix of up to 16 commands from `Spring.GetFactoryCommands(id, 16)`, with the same record shape as the generic queue. Normalize a validated empty Lua table to `[]`. |
| `queue_count` | Nonnegative full count from `Spring.GetFactoryCommandCount(id)`. This is the factory count, independent of the generic command queue. |
| `has_active_build` | Boolean established from the scoped `Spring.GetUnitIsBuilding(id)` read. Emit `false` only when the supported read and own-factory context establish that there is no current target. The raw target identifier stays outside this feature. |
| `build_progress` | Fraction from 0 to 1 from `Spring.GetUnitIsBeingBuilt` for the scoped active target. If `has_active_build` is observed `false`, progress is `not_applicable`. For an active build with missing progress, keep the non-observed status. |
| `stunned` | The second boolean return from `Spring.GetUnitIsStunned(id)`. It reports the engine's stunned state. Treat the cause of the stun as a separate question. |

When both queue and count are observed, queue length must equal `min(queue_count, 16)`. The queue is complete when the count equals its length, and truncated when the count is larger. A missing count leaves completeness unknown. A cap hit by itself cannot tell 16 orders from 20. Reject contradictory lengths when validating a record. A producer that encounters inconsistent reads records extraction failures for the affected fields. A stopped progress value alone cannot distinguish every cause of a stall.

## Player-visible announcements

`announcements` is a separate per-frame availability record. With an observed channel, `value: []` means no supported notification became available at that frame. Use `unsupported` for a capture that never collected the channel, `unavailable` when its availability is unknown at that frame, and `extraction_failed` for a known collection failure. The first supported kind is `enemy_commander_destroyed`.

```json
{
  "status": "observed",
  "observed_frame": 241,
  "value": [{"kind": "enemy_commander_destroyed", "observed_frame": 241}]
}
```

Use the actual player-scoped notification delivery point. Stamp the first observation cutoff by which the notification is available. If delivery occurs after frame `F`'s cutoff, it is eligible from the next captured frame. The event, channel, and containing record must agree on that frame. Emit the cue once at delivery and coalesce duplicate presentations of the same kind within that frame. A notification that remains rendered on later frames does not create fresh deliveries. v1 represents whether the cue occurred, without a kill count.

The event carries its kind and frame only. Never add a location, team, contact identifier, or inferred matching via audit callbacks. The fixture showed the announcement while the player had zero enemy contacts in LOS or radar. A global cue does not modify unit memory or populate `observed_destroyed_contacts`. Replay and live collectors earn observed status separately by verifying the acting player's delivery and timing. [Rendered frame evidence](data-02-03-contract-review.md#data-03-rendered-player-boundary)

## Validation and migration

Decode by `schema_version` and fail clearly for an unsupported version. Retain the legacy ingestion route for existing released datasets. A native audit snapshot cannot be relabeled as a player observation. Candidate 0.3 derivatives have their own version. A future v1 conversion from trusted scoped captures must represent absent channels with their measured availability and use a new output path and manifest. Keep the frozen match split and derive unit-keyed normalization using training matches only.

The [five synthetic records](../examples/data-03/observation-v1.jsonl) cover exact and truncated queue caps, an unavailable count, radar transition and last-seen history, an announcement with no visible enemy contact, an idle factory, and a capture with both new channels unsupported. Use them to start encoder work before a new capture is ready. The JSON Schema validates record shape and field types. Producer and integration checks also enforce causal frame comparisons, queue counts, token and episode boundaries, and notification delivery provenance.

From the repository root, validate the example records with a Python environment that has `jsonschema` and Draft 2020-12 support:

```bash
python3 - <<'PY'
import json
from pathlib import Path
from jsonschema import Draft202012Validator

schema = json.loads(Path('schemas/data03_observation_v1.schema.json').read_text())
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema)
with Path('examples/data-03/observation-v1.jsonl').open() as records:
    for line in records:
        validator.validate(json.loads(line))
print('v1 example records are valid')
PY
```

For release acceptance, run one producer-to-encoder-to-history sequence on a verified player-view capture. Check that zero and false survive, unavailable values stay masked, the factory prefix and count remain consistent, the global cue arrives once and never edits memory, and future frames or other match/perspective records cannot enter an earlier decision. Keep a separate positive control for the legacy loader. The synthetic fixture and shape check provide a starting point for those tests. [Team B handoff draft](data-03-team-b-v1-handoff.md)
