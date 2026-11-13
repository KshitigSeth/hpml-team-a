# DATA-01 complete-match validation

Issue [#1](https://github.com/Na00s/hpml/issues/1), branch `team-a`. Two independently executed full captures pass validation and have identical raw observation, command, pair and action-group files. The user approved publication and issue closure on November 5, 2026.

## Inputs and baseline

The match is `d2b6b16a453a0b1db4c263d5aa0bc683`, Great Divide V1, Recoil 2026.07.04, BAR test-31368-8379d65. Engine archive, map, replay and game-package SHA-256 match the original provenance. Every one of 18,518 pooled files passed decompressed size and MD5 verification (3,386,675,972 bytes). See [verified inputs](../../evidence/data-01/inputs.json).

The new first-minute capture reproduces 1,801 frames per team, 3,602 human rows, 36 paired orders and 19 player/frame groups with no missing joins. All three frozen example pairs match exactly after canonicalization. See [baseline comparison](../../evidence/data-01/baseline-comparison.json).

## Full-match coverage and boundaries

| Measurement | Both full captures |
|---|---:|
| First / last observation frame | 0 / 21,642 |
| Expected / observed frames per human player | 21,643 / 21,643 |
| Human observation rows | 43,286 |
| Gaia observation rows, separately | 21,643 |
| Missing / duplicate / malformed / out-of-order rows | 0 / 0 / 0 / 0 |
| Decoded / paired commands | 2,802 / 2,802 |
| Original order packets | 860 |
| Ordered player/frame groups | 534 |
| Unexplained joins / excluded commands | 0 / 0 |
| Diagnostic callbacks / dropped callbacks | 3,309 / 0 |

Player 0 maps to team 0 and contributes 2,273 command records; player 1 maps to team 1 and contributes 529. Gaia is not counted as a human perspective.

An observation at F is taken in GameFrame before that frame's main simulation update. Every target order at F is paired with F-1. Same-frame orders retain `(packet_index, command_index)`; no later or same-frame state substitutes for a missing predecessor.

The engine computes GameOver at frame **21,637**. The replay's first GAMEOVER packet is at **21,642**, its second at 21,644, and its final recorded frame at 21,788. Pinned engine source ignores incoming GAMEOVER packets and computes the event independently. Capture retains frames through the first recorded GAMEOVER; the observed five-frame offset is consistent with notification timing, but its exact upstream cause has not been traced. It is not a gap in the exported frame sequence. Frames after computed GameOver are explicitly terminal context. There is no invented F+1/post-terminal sample. The pinned game grants global LOS during its end sequence, so terminal observations need separate treatment in later training filters.

## Measured cost

Measurements use GNU time per stage on an AMD Ryzen 7 7700X host. Peak RSS is GNU time's maximum resident set statistic, not the sum of concurrent processes. Playback includes loading, recorded pregame and teardown; downloading and pool verification are excluded. Runs execute sequentially.

| Stage | full-a wall s | User CPU s | System CPU s | Peak RSS MiB | Output bytes |
|---|---:|---:|---:|---:|---:|
| Decode | 0.10 | 0.07 | 0.01 | 22.53 | 1,492,868 |
| Playback/export | 251.58 | 312.93 | 189.05 | 5,830.29 | 1,103,518,230 |
| Join | 9.53 | 8.67 | 0.49 | 27.39 | 92,410,393 |

The second run measured:

| Stage | full-b wall s | User CPU s | System CPU s | Peak RSS MiB | Output bytes |
|---|---:|---:|---:|---:|---:|
| Decode | 0.09 | 0.08 | 0.00 | 22.53 | 1,492,868 |
| Playback/export | 255.44 | 315.50 | 189.96 | 5,782.45 | 1,103,518,201 |
| Join | 9.60 | 8.70 | 0.53 | 27.41 | 92,410,393 |

These are two observed runs, not a statistical throughput study. Playback output totals differ slightly because logs contain wall-clock metadata; dataset files are identical.

The raw observation file is 1,095,904,500 bytes; paired records are 80,182,006 bytes. Output totals include regular files generated within each stage's directory; linked asset inputs are excluded. Requested playback speed is 20, while 721.4 simulation seconds / 251.58 total playback seconds is approximately **2.87× end-to-end**. This one run does not establish a worker-scaling curve or archive-wide throughput.

Joining uses an index of state-file byte offsets and reads payloads on demand. It retains O(frame-count) metadata rather than every decoded state payload; this is a one-match memory improvement, not a general distributed loader.

## Repeatability

Both independent captures use the same pinned engine/game/map/replay, settings and capture/validation source hashes. Raw SHA-256 is identical for observations, decoded commands, pairs and groups. The canonical comparison additionally normalizes JSON object keys and unit-set enumeration by ID, preserving exact numeric values, queue order and command order. There is no numeric tolerance or removed data field. See [comparison evidence](../../evidence/data-01/repeat-comparison.json) and [capture source verification](../../evidence/data-01/capture-source-check.json).

Full observations, orders and joined files are now versioned in `output/data-01/full-a` and `output/data-01/full-b`, together with the short baseline. See the [download and verification instructions](../../output/data-01/README.md); JSONL files use lossless gzip compression in ordinary Git. The restore command recreates the exact original bytes, sizes and paths recorded in the [artifact manifests](../../evidence/data-01/full-a/artifacts.json). Compact run manifests, coverage reports, metrics and sanitized engine audits are included. Raw player-identifying startscripts, engine logs and external game assets are not bundled.

## Gameplay evidence

The [five annotated transitions](transitions.md) retain original packets, F-1 inputs and subsequent focused observations. Construction, a three-unit move, combat damage, death with delayed cleanup, and LOS entry/exit are covered. Death and nonfatal visibility loss use explicitly separated privileged corroboration. The [JSON index](../../evidence/data-01/transitions/index.json) lists exact frames and IDs.

## Discrepancies and limits

- The first baseline validator incorrectly compared Lua single-precision seconds with Python double precision. Validation now permits only float32-scale timestamp rounding and treats frame IDs as authoritative. Raw records were not modified; independent canonical comparison remains exact.
- GameOver callback and recorded GAMEOVER packet differ by five frames; both are preserved and their roles are distinct. The exact source of this timing offset remains unproven; it is the remaining timing investigation, not an unexplained missing-data event.
- The construction example requests Y=244.6579132 and exports Y=244.8019257, a 0.1440125 placement-height difference. Type and horizontal position agree; the exact cause of the height difference was not traced. Both values remain in the evidence.
- A unit can remain in the exported list with negative health after UnitDestroyed; the reviewed example is removed forty frames later. Unit-list membership alone is not an alive/valid-target mask.
- Diagnostic callbacks differ from original command counts. They are per unit, include game defaults and can miss commands consumed by game logic; original packets remain the labels.
- Pinned content produces configuration, feature/model, texture/shadow and sound warnings. Every pooled file verifies; warnings remain documented rather than changing the game. There are no reported replay desyncs or unexplained capture gaps. Lua memory pressure causes emergency collection; its cost is included in playback measurements.
- The observation schema still omits radar-only contacts, remembered enemies, terrain/features and other fields. Enemy-property visibility needs its own audit. Unsupported packet families are not idle labels. This result validates one compatible complete match, not a complete observation schema or an archive-wide corpus.

## Review

Use the [reproduction guide](reproduce.md), [running work log](work-log.md) and numeric evidence. All 17 tests, Python compilation, whitespace checks and five transition evidence invariants pass; see [review checks](../../evidence/data-01/review-checks.json) and [test results](../../evidence/data-01/test-results.json). The [final issue audit](audit.md) verifies each requirement and checks raw artifacts directly rather than trusting summary flags. The implementation and deliverables are ready for user review. Human teammate reproduction and issue closure remain review activities; no teammate reproduction is claimed by an automated rerun.
