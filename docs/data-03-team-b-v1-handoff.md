# Draft handoff to Team B

Hi Team B,

We’ve frozen the player-observation interface as `data03-observation-v1`. It carries forward candidate 0.3’s scoped contacts, field availability, radar masks, and timestamped last-seen memory. The aim is to let the model use what the player could know at the time of a decision and keep real zeroes distinct from hidden or uncaptured values. Two additions address differences we observed between the previous format and the actual game. [Schema guide](https://github.com/Na00s/hpml/blob/data-02-03-observation-contract/docs/data-03-observation-schema-v1.md) · [Versioned schema](https://github.com/Na00s/hpml/blob/data-02-03-observation-contract/schemas/data03_observation_v1.schema.json)

- **Own factories** get a separate capped factory queue, full queue count when available, an active-build flag, build progress, and stunned state. The generic queue stayed empty in our fixture during both active and blocked production. Preserve order and availability so 16 returned commands with a total of 20 encode as truncated, and a missing total leaves completeness unknown.
- **Player-visible announcements** get a separate timestamped channel. The BAR HUD showed `enemy_commander_destroyed` outside LOS and radar. In v1 the cue is a global event with no target or location. It can enter a later decision's history, and last-seen contacts age independently. An observed empty list means no delivery at that frame. An unsupported channel means the source never collected it.

Could the B01/B04 owner pair with the DATA-07 loader owner on a small ingestion change? The fastest first pass is to use the five v1 fixture records. The regular producer still needs to emit both new channels, so the fixtures let you start before the next capture. [JSONL fixtures](https://github.com/Na00s/hpml/blob/data-02-03-observation-contract/examples/data-03/observation-v1.jsonl)

1. Route `data03-observation-v1` explicitly and fail clearly on unsupported versions. Keep a regression check for the legacy route. When we fed 0.3 directly to `FeatureSpec` at `2fc34f4`, genuine records came out with zero units, zero resource features, and no frame. That gives us a concrete failure case to prevent. [Encoder audit](https://github.com/Na00s/hpml/blob/832ae2a/evidence/data-03/candidate-03-validation-v1/team-b-consumer-audit.json)
2. Encode the fixture sequence at frames 239–241. Preserve the masks, queue order and count, memory ages, and viewing team. Check that counts 16 and 20 stay distinguishable with the same 16-entry prefix. The event on frame 241 must first be eligible for a later decision, and it must leave the remembered enemy record intact. Verify the separate idle and uncaptured-channel examples too.
3. Run one encoded sequence through B04’s actual history path. Check match and perspective resets, and verify that changing a future frame leaves earlier inputs unchanged. Use the per-match unit-type lookup for observed definitions and build IDs, and keep recipient and target alignment separate. [Unit-ID handoff](https://github.com/Na00s/hpml/blob/e84cd2f/docs/data-02-03-implementation.md#match-scoped-unit-ids)

Please share the commit and one encoded fixture batch when that passes. I can pair on field mapping and verify the same path on a real v1 capture once it’s ready.

Thanks,

David
