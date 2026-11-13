# DATA-03 visibility audit and review request

Prepared November 13, 2026 for the BAR supervisor and consuming teams. Status is implementation and controlled engine validation complete for the pinned fixture, with shared schema decisions awaiting review.

## Scope and implementation

The project audits whether extracted observations respect player knowledge before training. The legacy full-read exporter exposed masked enemy health and omitted radar contacts in the inspected replay intervals. We implemented a player-scoped adapter with explicit availability statuses, exact engine radar coordinates, conservative contact identities, last-seen memory with ages, own resource/queue whitelists and strictly causal history selection.

Feature construction is in `scripts/restricted_view_adapter.py` and `scripts/player_observation.py`. `feature()` rejects observation timestamps later than the current frame. `PlayerObservationBuilder.step()` maintains per-match/per-perspective memory and rejects duplicate or reversed frames. `history_window()` selects only frames earlier than the target and rejects mixed match/perspective histories. The production model normalizer is a downstream component whose implementation has not been supplied in this checkout.

## Evidence

The pinned configuration uses Recoil 2026.07.04, BAR test-31368-8379d65 and Great Divide V1. Both real replay perspectives were converted and independently checked, totaling 13,002 frames and 186,645 current contact occurrences.

The matched-startup-v3-20261113 artificial sandbox passed eleven controlled checkpoints in each perspective. They cover initial hiding, LOS entry, masked health intervention, LOS-to-radar, radar exit, reacquisition, hiding, destruction outside detection, a new enemy, an allied-vision control and allied-only visibility. Player and restricted-spectator API captures match across all 1111 frames, including own command queues and resources. Numeric unit IDs and perspective provenance labels are omitted for cross-run comparison. Selected world checkpoints match.

The first comparison exposed a genuine startup queue difference. A player-only INSERT STOP was traced using synced queues and command events. The final sandbox applies the same narrow startup command restriction to both modes. The player audit records the inserted STOP being blocked at frame 59. This control is part of the reported experiment.

All indexed artifacts in the downloaded final bundle were hash-verified. Both scenario validators and comparison/queue diagnostics were rerun locally. The repository suite passed 87 tests, including privileged-payload invariance, masked fields, history causality, reset boundaries and Lua fixture regressions. The filter was also exercised through the retrieved pinned command-unpack function and handler dispatcher.

Primary evidence is `evidence/data-03/matched_startup_v3_verified.json`. Reproduction instructions and detailed findings are in `docs/data-03-controlled-suite.md`, `docs/data-03-adapter.md` and `docs/data-03-visibility-audit.md`. Rules are recorded in `schemas/data03_visibility_rules.json`.

## Decisions requested

1. Accept engine-reported noisy radar coordinates with uncertainty explicitly unavailable when the engine exports no bound. Approve conservative suppression of typed-radar identity/properties, or specify additional fields and validation needed.
2. Accept opaque contact tokens that reset after detection gaps and conservative suppression of identity rebinding. Approve the default last-seen memory policy, stale-property ages and optional explicit TTL. Hidden destruction currently generates no player-observed destruction event.
3. Accept own-only queue/resource whitelists and the current 16-command queue cap for initial experiments. A cap hit leaves queue completeness unresolved. Agree how consumers represent truncation and availability statuses.
4. Review the API-to-human/UI information boundary for the included fields. Identify any additional scenario required before using a field in the shared schema.
5. Confirm that downstream normalizer/feature/history owners will preserve statuses, perspective boundaries and strict earlier-frame inputs. Review their implementation when available.
6. Confirm whether these results and agreed restrictions satisfy Issue #3. Record accepted restrictions, follow-up owners and any additional acceptance test in the issue before approving schema v1.

## Suggested message accompanying the branch

DATA-03 now has a player-scoped observation adapter, explicit property masks, radar/memory semantics and a reproducible controlled suite. All 22 scenario checks passed, and the matched-startup player/spectator API comparison passed across 1111 frames including queues. Please review the attached report and candidate rules, particularly radar identity/uncertainty, memory/reacquisition and queue truncation. Can we agree which fields and restrictions to adopt for schema v1, identify the downstream normalizer/history owner, and confirm what remains before closing Issue #3?
