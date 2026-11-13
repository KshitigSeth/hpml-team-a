# DATA-02: observation field inventory and complete-match coverage

Deliverable for [issue #2](https://github.com/Na00s/hpml/issues/2), prepared November 6, 2026 on `data-02-field-inventory`, based on DATA-01 commit `8d6792b`. This audits the current observation subset, measures what it captures, and identifies what is missing. It does not certify that the subset is a complete or player-safe training representation. Controlled visibility tests remain DATA-03 work.

## Inputs and reproducibility

The input is the independently reproduced GCP export of replay `d2b6b16a453a0b1db4c263d5aa0bc683`: Recoil 2026.07.04, BAR test-31368-8379d65, Great Divide V1. The user ran the baseline and full-match driver; both reported compatible/valid. The downloaded raw state file is **1,095,904,500 bytes**, SHA-256 `37c6346d9d020e1d6e66875c8069278e92438cb440ffee931d7c33f1144d72a6`, exactly matching DATA-01's committed artifact manifest. GCP stage timings and logs were not downloaded; this report does not invent measurements for that run.

Machine-readable artifacts:

- [Field inventory](../schemas/observation_field_inventory.json): sources, units, ranges, cadence, availability, missing-value rules, proposed omissions and verification limits.
- [Coverage and ranges](../evidence/data-02/field_coverage.json): raw presence counts, exact denominators, perspective scopes, observed keys and numeric ranges.
- [Availability classification](../evidence/data-02/availability_summary.json): present/empty/null, non-applicable queue omissions and unexpected missing counts. Hidden/unavailable counts are explicitly unknown rather than falsely reported as zero.
- [Gameplay checks](../evidence/data-02/gameplay_checks.json): opening record and 47 source-checked excerpts across construction, movement, combat, death and visibility.
- [Analysis provenance](../evidence/data-02/provenance.json): code/data hashes, arguments, check results and completion boundary.

Run from the repository root, using the full export retained under ignored `output/`:

```bash
python3 scripts/profile_state_fields.py output/data-02/full-a/bar_state_frames.jsonl \
  --human-team 0 --human-team 1 --terminal-start-frame 21637 \
  --out evidence/data-02/field_coverage.json
python3 scripts/check_data02_scenes.py output/data-02/full-a/bar_state_frames.jsonl \
  --out evidence/data-02/gameplay_checks.json
python3 scripts/summarize_data02.py
python3 -m unittest discover -s tests -v
```

The profiler also accepts the `.jsonl.gz` input directly. Its hash is always over decompressed bytes. Human IDs come from DATA-01's player/team mapping; the terminal boundary comes from its engine audit. These inputs must be changed for another match. Profiling wall time is descriptive and changes between runs; all data counts should remain the same. Gameplay checks currently target DATA-01's pinned match.

## Scope and denominators

There are **64,929 state rows**, including **43,286 human-perspective rows** and **21,643 Gaia rows**. Each team covers frames 0 through 21,642 inclusive. Per-team ordered-row checks find no gaps, adjacent duplicates or reversals; full-match completion validation remains DATA-01's responsibility.

For coverage used below, retain only teams 0 and 1 and frames **less than 21,637**: **43,274 rows**. Conservatively separating the GameOver frame and everything after it removes **12 human rows**. This avoids treating end-sequence information as normal training input; it is not a final training filter. Gaia has empty unit collections in this capture and is excluded from player statistics.

A unit occurrence means one exported unit in one perspective at one frame; it is not a unique unit or an independent sample. Repeated views and adjacent frames are correlated. Empty arrays contribute no opportunities for child fields. The profiler reports missing ancestors once per parent, so queue-child totals combine unit omissions and actual queue entries; they must not become a single completeness percentage.

## Captured information

The active path is `widget:GameFrame -> conservativeView -> unit/resources`. `engineView` is an unused helper and has different visibility semantics. The DATA-01 widget adds lifecycle and completion diagnostics; `bar_proof_common.lua`, which forms observations, is unchanged from main.

The exporter reads spectator state and admits allied units plus enemies in current line of sight. It exports the viewing team's metal/energy, unit identities/types/teams, position, health and maximum health, paralysis, capture progress, construction progress, LOS metadata, and own-unit queues. Queues contain raw IDs, parameters, tags and option flags; negative IDs request construction. Definition and custom command IDs depend on game version. Static unit capabilities are not embedded.

Raw snapshots are nominally 30 Hz and occur before the frame's main simulation update. Team resources include values from prior accounting updates; snapshot cadence does not imply that every economic value refreshes at 30 Hz. Requested actions remain event-driven; a separate join uses F-1 for an action at F. This issue does not define the policy decision rate.

## Measured coverage

In the **43,274 preterminal human rows**, every inventoried row/resource field is present. The **2,293,195 unit occurrences** contain every inventoried non-queue field and all three observed LOS keys. There are no null or malformed-container counts, and no unexplained missing keys among inventoried paths. This measures structural presence only; omitted game features and excessive visibility can coexist with perfect presence.

Of those unit occurrences:

- **2,123,726** belong to the viewing team. All have a queue representation: **1,750,427 empty** and **373,299 nonempty**, with **791,742 queue entries**. Empty queues serialize as `{}` and should be normalized explicitly to `[]`.
- **169,469** are non-own units. Every one omits its queue, matching the exporter's own-team-only rule; no non-own queue is exposed. This match has one player per ally-team, so it does not exercise allied-but-not-own queue behavior.
- **10,900** own queue snapshots reach exactly **16 entries** (2.92% of nonempty queues). The exporter does not record total queue length. These are possible truncations, not proof that a seventeenth order existed.
- **97,042** occurrences have `0 <= buildProgress < 1`. Observed construction progress spans 0 to 1.
- **616** occurrences have health `<= 0`. Observed health spans **-52,137.04296875 to 3,714.03466796875**. Do not assume nonnegative health or use list membership as an alive/recipient-validity mask.

All nested unit, LOS, queue and option keys observed in this match are represented in the inventory; an automated test checks this. The absence of other keys here does not prove they never appear in other versions or scenarios. Per-path distributions and numeric ranges are in the coverage JSON. Bounds are observations, not API constraints.

## Opening and gameplay checks

The independent check rereads the entire hash-verified export. It compares selected unit dictionaries, resources, phase and omitted-unit counts exactly with **47 saved DATA-01 excerpts**, preserving privileged labels. It also saves team 1's full opening observation at frame 4. This is verification against engine-exported evidence, not a new graphical gameplay review or proof of player-side property availability.

Opening, team 1 frame 4: metal and energy are both 1,000 with storage 1,000. Unit 24502 has definition 303, health/max-health 3,700, build progress 1, an empty `{}` queue and position `[2655, 245.0899658203125, 3750]`. Its paralyze value is 3,931.25, illustrating why that field must not be interpreted as a 0..1 fraction.

Construction: team 1's unit 25562 appears at frame 106 and reaches build progress 1 at frame 292. Its earlier build request and F-1 input are preserved in [the construction evidence](../evidence/data-01/transitions/construction.json). Type/horizontal position link the sequence; the placement-height offset remains unexplained.

Combat: team 0's completed unit 1568 changes from health 280 at frame 5843 to approximately 266.112 at 5844 and 252.113 at 5845. [Combat evidence](../evidence/data-01/transitions/combat.json) includes the earlier attack request and recipient/target references. It cannot identify which attacker caused the damage.

Death: the privileged UnitDestroyed callback occurs at 5901, health becomes negative at 5902, and unit 1568 remains listed until removal at 5941. The callback is separate audit evidence, never an input feature. [Death evidence](../evidence/data-01/transitions/death.json).

Visibility: enemy 24502 enters team 0's LOS view at 5668 and exits at 5762. Separate owner-view evidence shows it still exists after exit. Absence in one player's view therefore does not establish death. Radar-only contacts and remembered positions are absent, so this scene cannot validate them. [Visibility evidence](../evidence/data-01/transitions/visibility.json).

The [DATA-01 annotations](data-01/transitions.md) explain group movement and the audit/player separation in more detail. Source checks do not silently reclassify owner records as opponent inputs.

## Availability, unknown values and leakage risk

Lua nil removes object keys; nonfinite numbers become JSON null. Empty tables become `{}` for queues and unit collections. The serializer supplies no universal reason code. The report separates mechanically observed states from semantic explanations:

- Present: serialized value exists; it can still be stale or more privileged than player knowledge.
- Not applicable: this exporter intentionally omits non-own queues.
- Unexpected missing: applicable captured fields absent after those queue omissions are accounted for; zero in this match's inventoried fields.
- Unsupported: candidate information is not exported; engine availability is not disproved.
- Hidden versus unavailable: not identifiable in general from this output, so reported as unknown.

Enemy properties are read under full spectator access and then filtered at the unit level. Seeing an enemy does not automatically establish access to its exact health, paralysis, capture, queue, resource information or flags. No controlled per-property boundary test has been run here. **Use DATA-03 to establish these rules before approving the observation as player-safe.** Normalization and history consumers must preserve unknown-value distinctions and causality.

## Prioritized omissions and extraction costs

The machine inventory treats these as **awaiting investigation**, not as agreed deliberate exclusions. Proposed costs are qualitative; isolated per-feature engine benchmarks have not been run.

**P0, correctness and information boundary:** add explicit per-property availability rules, an alive/validity representation, radar-only contacts with engine uncertainty, last-seen memory with age and causal updates, and a separate richer audit record. These distinguish hidden from dead targets and prevent spectator information entering policy inputs. Alive/status/availability additions likely require per-unit work each sampled frame; memory adds per-perspective state and lifecycle/reset logic. Radar cannot be implemented by copying true spectator positions.

**P1, production and economy:** audit complete factory/build queues, queue length and truncation flags, build/command progress, resource sites, reclaimable wreckage and per-unit settings. The current generic queue and team totals cannot reliably distinguish idle from blocked production. Counting queues adds per-unit calls; exporting full queues adds variable serialization cost. A controlled idle-versus-blocked fixture remains needed.

**P1, movement and combat:** audit velocity/heading, observable weapons/cooldowns/ammunition/shields, experience/status effects, transport state and relevant projectiles/events. Positions and health alone do not expose weapon readiness. Per-unit/weapon/projectile costs scale with active entity counts; cadence and reduction choices require measured comparisons.

**P1, map and static context:** map geometry, terrain/passability, dimensions, resource sites, environment and pinned unit definitions/capabilities. These support pathing, buildability, faction and cost reasoning. Static map/definition export can be amortized per asset/version; dynamic terrain/environment needs update semantics. Exact field sources, units and validity remain to be specified where not audited.

The existing full-a DATA-01 reference measured playback/export at **251.58 s wall, 5,830.29 MiB peak RSS**, with **1,095,904,500 raw state bytes**. These are David's pinned-host measurements, not measurements of our GCP VM. The source-audited exporter flushes output each frame and loops over all units per team; added fields can increase API, memory and serialization costs. [Reference stage costs](data-01/results.md). The local coverage profiler's elapsed time is recorded separately and is not playback throughput.

## Review handoff

The inventory, full-match coverage and opening/combat examples are ready for teammate review. The code and evidence remain local; this work does not close issue #2 or modify GitHub/Linear.

Before closing the issue, ask the reviewer to confirm the candidate priorities and which omissions the model team will accept. Record the pending accounting intervals, optional API return shapes and controlled idle/blocked example explicitly. DATA-03 owns the comprehensive visibility scenario suite; other teams must acknowledge the representation limitations rather than treating this report as complete human-state reconstruction. Multi-ally, radar-only and broader map/faction/version coverage are not established by this single duel.
