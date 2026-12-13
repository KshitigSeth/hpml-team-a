# Draft handoff to Team B

Hi Team B,

We’ve frozen `data03-observation-v1`, the format Team A will use for future player-view observations. Each record describes one player’s view at one game frame. The goal is for replay training and live play to give the model the same information at decision time. A model trained on spectator-only details can look better offline because it knows things a player couldn’t. It can also miss important cues if the capture drops information the player actually saw.

The core format comes from candidate 0.3. Contacts and own resources carry explicit availability, so a real zero stays distinct from a hidden or uncaptured value. When a unit leaves line of sight and appears only on radar, the model gets the game-reported blip position. The blip’s team and identity are masked, and its token is separate from the last sighting. Last-seen information keeps its original observation frame and age. This lets the model reason about a possible connection using player-visible information.

V1 adds two fields based on what we saw in the game:

- **Own-factory state.** The generic queue looked empty in our fixture during both active and blocked production. The new factory block has its own ordered queue, full count when available, active-build flag, progress, and stunned state. A prefix of 16 with a count of 20 means the queue was truncated. An unavailable count leaves completeness unknown.
- **Commander announcements.** The HUD reported an enemy commander’s destruction even while the player had no enemy contact in line of sight or radar. V1 captures that cue as a timestamped global event. It carries no position or contact ID, so it leaves last-seen memory intact. An observed empty list means the channel was sampled and no announcement arrived. An unsupported channel means the capture never collected it.

**What this means for the loader.** In our check, `FeatureSpec` at `2fc34f4` encoded the legacy fixture successfully. Given three candidate 0.3 records with 5, 5, and 4 contacts, it returned zero units, zero observed resource features, and no frame for all three, without an error. Existing DATA-01 and DATA-05 runs can use their legacy loader. For v1, route by `schema_version` and raise a clear error for versions the loader does not support. [Encoder audit](https://github.com/Na00s/hpml/blob/832ae2a/evidence/data-03/candidate-03-validation-v1/team-b-consumer-audit.json)

The quickest integration check is to encode the five v1 fixtures. In particular, run frames 239–241 through B04 history and verify that masks, memory ages, and factory counts survive, and that the frame-241 announcement is available only to later decisions. Check that history stays within one match and player perspective. For unit types and build orders, use the match-scoped definition lookup. Recipient and target IDs still identify individual units. The fixtures are ready now, and the regular producer still needs to emit both new channels before the same checks can run on real v1 data. [Schema guide](https://github.com/Na00s/hpml/blob/b234eff/docs/data-03-observation-schema-v1.md) · [JSONL fixtures](https://github.com/Na00s/hpml/blob/b234eff/examples/data-03/observation-v1.jsonl) · [Unit-ID lookup](https://github.com/Na00s/hpml/blob/e84cd2f/docs/data-02-03-implementation.md#match-scoped-unit-ids)

Thanks,

David
