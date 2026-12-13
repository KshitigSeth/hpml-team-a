# DATA-02 and DATA-03 completion plan

Owner: David. Branch: `data-02-03-observation-contract`, based on `team-a` at `bfb6bb8`.

Deliver a reviewed inventory of what the exporter captures, a versioned player-observation contract with reproducible evidence, and a match-scoped unit vocabulary that the training loader can consume. Work on the inventory, evidence recovery through a fresh capture, and unit mapping can start together. The training handoff uses small fixtures first and the actual consumer for final acceptance. [DATA-02 issue](https://github.com/Na00s/hpml/issues/2) · [DATA-03 issue](https://github.com/Na00s/hpml/issues/3)

The wire contract is frozen as `data03-observation-v1`. It carries forward the candidate 0.3 visibility rules and adds **own-factory state** and a separate **player-visible commander-announcement channel**. Capture, replay/live parity, and consumer validation remain implementation and release gates. Version any incompatible change to the frozen contract explicitly. [Schema and implementation status](data-03-observation-schema-v1.md)

## 1. Reproduce the baseline

1. Record the baseline commit, input SHA-256 values, asset versions, host configuration, and commands. Preserve new outputs in fresh run directories. Run the baseline test suite with Python and Lua 5.4 available on `PATH`. Keep the baseline checkout or commit available for reruns.
2. Restore the DATA-01 `full-a` capture and rerun the DATA-02 profiler and scene checks. Expect 43,274 preterminal human rows, 2,293,195 unit occurrences, and 47 source-checked excerpts on the pinned replay. The preterminal cutoff is frame 21,637 on this match. Compare the counts and source SHA with the saved evidence. Record any report differences and exclude timing from equality checks. [Inventory baseline](data-02-field-inventory.md) · [Published DATA-01 artifacts](../output/data-01/README.md)
3. Retain the DATA-03 candidate adapter and policy as the starting point. The prior artificial run passed 11 checkpoints in each mode and matched 1,111 frames under a shared startup-command control. The comparison omits numeric engine unit IDs and perspective provenance labels, and applies to the controlled API fixture. Use it as the baseline for the new run and review the human/UI boundary separately using player-visible evidence. [Verified run](../evidence/data-03/matched_startup_v3_verified.json) · [Review report](data-03-review-report.md)

```bash
python3 -m unittest discover -s tests -q
python3 scripts/restore_data01.py --run full-a
mkdir -p output/data-02
baseline_out=$(mktemp -d output/data-02/observation-contract-baseline.XXXXXX)
states=output/data-01/full-a/data/bar_state_frames.jsonl
python3 scripts/profile_state_fields.py "$states" \
  --human-team 0 --human-team 1 --terminal-start-frame 21637 \
  --out "$baseline_out/field_coverage.json"
python3 scripts/check_data02_scenes.py "$states" \
  --out "$baseline_out/gameplay_checks.json"
```

## 2. Finish the field inventory and controlled production checks

1. Review `schemas/observation_field_inventory.json` against the pinned engine/game sources and the active exporter. For each candidate field, record the API and scope, units, type, valid bounds where established, observed range, source update cadence, capture cadence, availability by relation and detection state, unknown representation, and collection cost. Distinguish API contracts from measured ranges and 30 Hz snapshots from slower source refreshes. Cover the existing candidate families, including production/economy, combat/movement, map/static context, and visibility. Record evidence and a model-team decision for deliberate omissions or fields deferred beyond the approved schema. [Current catalog](../schemas/observation_field_inventory.json)
2. Build a controlled own-factory fixture with idle, active production, and a queued build that is demonstrably blocked. Verify the blocking condition from synchronized audit state and capture the information actually observable by the player at the same phase. Use a verified game mechanism for the block, hold the factory type and other inputs fixed where practical, and record the expected queue and progress before the run. If player-visible fields cannot distinguish the conditions, publish the ambiguous example and its implication for the model.
3. Exercise own queues at 0, below 16, exactly 16, and above 16 entries, along with allied/enemy views and supported optional API shapes. Verify queue count or truncation against the pinned API and audit truth where the API exposes it. Represent a cap hit with unknown completeness when the total is unavailable. Normalize a valid empty `{}` to `[]` while preserving hidden, unavailable, unsupported, and extraction-failure states separately. Check queue order, relevant build IDs, and frame/phase. Capture changes around resource accounting updates and record observed intervals where the exact cadence remains unestablished.
4. Publish updated machine-readable coverage with perspective, terminal, unit-relation, and field-applicability denominators. Preserve valid zero, false, empty, null, absent, hidden, unavailable, unsupported, and unexpectedly missing as applicable. Use the initial full match for coverage continuity and controlled fixtures for semantic claims. Give each new schema field an observable fixture or a documented disposition.
5. Implement the v1 `factory` block for owned factories in the guarded player observation. Keep the ordered factory queue separate from the generic unit queue. Read the first 16 factory entries, total count, whether a build is active, active build progress, and stunned state. Match the queue prefix and count against the controlled 0, 3, 16, and 20 cases. Validate the active-to-stunned transition, mask other teams' factory state, and distinguish a missing count from a known count of zero. Preserve unsupported status on historical inputs that lack these reads. Capture new replay or live samples before claiming coverage of these fields on a released dataset. [Measured production and relation cases](data-02-03-contract-review.md#data-02-field-evidence) · [Frozen factory contract](data-03-observation-schema-v1.md#own-factory-state)

**Acceptance.** A reviewer can reproduce coverage from the published full match, tell what the model can observe, explain all applicable omissions and ambiguous queue states, and trace the idle/blocked result to engine-side and player-side evidence. Record the approved field dispositions and consumer acknowledgment before asking for DATA-02 closure.

## 3. Publish and approve the visibility contract

1. Use the published matched suite as the reference. For new capture runs, pin Recoil, the game/map and overlay inputs, seed 1701, and the shared startup command rule. Save the complete active-player and restricted-spectator traces, manifests, logs, settings, overlay, per-run artifact indexes, validation and comparison outputs, and queue diagnostics. Investigate fixture failures in fresh run directories. [Published verification](../evidence/data-03/observation-contract-v1/verification.json) · [Runner and reproduction details](data-03-controlled-suite.md)

   ```bash
   python3 scripts/run_controlled_suite.py \
     --engine runtime/engine --assets runtime/data \
     --out output/data-03/observation-contract-matched-reproduction --seed 1701
   ```

2. Rerun `validate_controlled_visibility.py` for both perspectives from each saved probe JSONL and `infolog.txt`, and run `compare_controlled_perspectives.py` on the two restored run directories. Confirm that both runs reach all 11 expected checkpoints, cover the expected 1,111 frames and preserve the controlled world and startup-command comparisons. Rerun the queue diagnostic from the same two directories via `diagnose_controlled_queues.diagnose`, as the suite runner does. Treat an unmatched world or command state as inconclusive for API equivalence. Record any intentional new scope in its own fixture or version.
3. Use the rendered checkpoints to verify the player-facing boundary. v1 keeps the conservative radar policy, per-field availability, elapsed observation age, and resets from candidate 0.3. Keep the engine-provided radar position and record the uncertainty bound as unavailable. Continue property-level UI verification, including enemy health and tooltip behavior, wherever a property is admitted. [Rendered review](data-02-03-contract-review.md#data-03-rendered-player-boundary)
4. Implement the v1 `announcements` channel at the point where BAR delivers the player-visible enemy commander destruction notification. Capture its first eligible observation frame, scoped to the acting player. Latch delivery once and coalesce repeated presentations of the same event within a frame. Use a global event kind with no contact, team, or position payload. In the controlled out-of-vision destruction case, verify HUD delivery and frame alignment, unchanged memory, duplicate suppression, and silence when the scoped UI receives no notification. Compare replay and live delivery before declaring parity, and mark an uncaptured channel unsupported. [Frozen announcement contract](data-03-observation-schema-v1.md#player-visible-announcements)
5. Validate producer output against v1. Exercise observed zero, false and empty values, unsupported old capture channels, privileged payload changes, and late or future input. Publish complete lossless captures and checksums for new fixtures. From a fresh GitHub checkout, verify reconstructed file hashes and rerun the relevant validators. Keep controlled examples outside training manifests. [Current bundle builder](../scripts/controlled_artifacts.py)

**Acceptance.** A teammate can retrieve the full capture and reproduce validation, including the new factory and announcement cases. Record the UI boundary and supported capture paths with the reviewers. Run the consumer checks in Section 5 before recording readiness for training or asking for DATA-03 closure. The v1 wire contract is frozen now so the producer and consumer can implement against the same interface.

## 4. Hand off stable unit identity

1. Use the existing `unit_registry.py`, two pinned unit manifests, and append-only vocabulary. Resolve identifiers with the replay's game version and actual lobby options. Track the match-scoped table fingerprint and vocabulary version. Keep unit-instance/contact identifiers distinct from unit-definition identifiers, and never populate an identity that the player mask hides.
2. Produce a per-match table manifest for all 20 published matches. Check that the 17 standard and three extra-unit matches map correctly, using captured commanders and build orders as independent spot checks. Include a fixture where raw `defID` 344 resolves to different names under the two tables, and one where the same stable name has different raw IDs. Validate observation `defID`, build commands with negative IDs, and nested queue build IDs using the same table. Preserve raw IDs and original ordering for audit. Leave other command IDs and parameters unchanged.
3. Coordinate with the extraction owner to compare the registry prediction with `bar_unit_table_widget.lua` output on pinned standard and extra-unit cases and during the second-version playback pilot. Use `unit_registry.py check-export` for an exact comparison. Flag unsupported or non-exact cases such as `tweakdefs` for engine-table validation or exclusion. Mark observed unresolved mappings explicitly. The second-version table handoff carries its own validation status and can follow the pinned-release handoff. [Registry evidence and commands](version-adapt.md)

**Acceptance.** Each eligible released match has a reviewable table and stable-name mapping with no silent fallback. Give Person 2 the build-ID fixtures and give Person 4 the versioned map, expected results, and train-only refit requirements. Person 4 publishes corrected unit-keyed derivatives under a new version while preserving the frozen 14/3/3 assignment and published captures.

## 5. Test the handoff through the real consumer

| Partner | David delivers | Joint check |
|---|---|---|
| Person 2, actions | Queue masks, build-ID mapping, and frame/phase examples | A build ID means the same thing in the observation and action path. The action owner confirms the timing contract and reviews DATA-05 acceptance. |
| Person 3, extraction | Engine-table export requirements, table fixtures, and the artifact boundary | Prediction and exported tables agree on supported cases. The extraction owner runs version playback and scale measurements. |
| Person 4, training | Frozen v1 schema and example records, candidate checkpoints, stable unit lookup, and explicit excluded fields | Add explicit v1 dispatch, encode own factory snapshots and the independent announcement channel, and validate the actual preprocessing, normalization, and history path. Verify mask and age preservation, held-out isolation, past-only frames, and resets between matches, perspectives and episodes. |

Provide a minimal fixture bundle early so the other lanes can start in parallel. For the final consumer test, vary privileged payload and future frames independently, test valid zero versus missing, check cap-hit queue handling, and switch match/perspective with overlapping raw IDs. Compare produced features and histories against golden outputs. Check that changing validation/test inputs leaves fitted training statistics unchanged. Keep one pinned real-path run and a compact reproducible test with version IDs, input hashes, commands, and results. If the production consumer is still pending, keep that acceptance gate open and record which tests have passed against the fixture harness.

Team B can use the v1 examples before new captures are available. Check that an observed empty notification list differs from an unsupported channel, a notification at frame F is available only to later decisions, and the notification neither erases a contact nor changes a radar identity. Keep genuinely missing factory totals masked and preserve `false` for an explicitly unstunned or inactive factory. [Team B handoff draft](data-03-team-b-v1-handoff.md)

## Six-week performance-engineering loop

These are suggested weekly checkpoints. The correctness work above can run in parallel with the measurements. The performance experiment should target the observation preprocessing path, with output equivalence checked against a baseline that implements the **same** field and visibility contract.

| Week | Step | Evidence to save |
|---|---|---|
| 1 | **Baseline** | Pin a working unoptimized adapter path and a workload with ordinary and high-entity/queue records. Use verified restricted inputs for adapter work, and the full DATA-01 match for the separate inventory workload. If the contract changes after Week 1, freeze a second, unoptimized baseline implementing the final contract before comparing implementations. |
| 2 | **Profile** | Separate engine API collection, serialization, disk read/write, decode, observation adaptation and memory updates, and unit-ID mapping. Check loader handoff timing with Person 4 where available. Log elapsed and CPU time, peak RSS, bytes, frames/sec, and unit occurrences/sec. Identify the dominant resource and stage before choosing a change. |
| 3 | **Optimize** | Test one technique justified by the profile. Candidates are resolving an immutable table once per match if recurring lookup setup dominates, or streaming equivalent records if intermediate materialization dominates memory or I/O. Add up to two more techniques only if the profile supports them. Keep fields, frame cadence, ordering and precision fixed. |
| 4 | **Re-measure** | Repeat baseline and candidate on the same inputs, code configuration, host, resource limits and cache regime. Record cold and warm runs separately if relevant, repeat enough to see variability, and preserve stage and end-to-end measurements. |
| 5 | **Validate** | Compare canonical output records and order, masks and values, frame coverage, contact identity and memory age, queue semantics, and stable unit mapping. Rerun the golden and actual consumer checks. Report a correctness failure or an inconclusive speed result when the evidence warrants it. |
| 6 | **Explain** | Publish the baseline and candidate commits, profile, commands, timings and spread, output-equivalence results, limiting resource, and why the change affected it. Report the workload and hardware boundary and any end-to-end impact actually measured. |

### What already counts as performance engineering

- **Native capture packing and field deltas.** Earlier Team A work compared JSON unit deltas, native unit deltas and native field deltas on a repeated, fixed unit-heavy section. The median capture window fell from 32.49 s to 19.50 s, and raw state size from 69.28 MB to 4.28 MB. Whole-process time on that workload fell by 5.8% because it included startup and prefix playback. Stage measurements showed lower serialization time, and independent checks covered exact canonical observations and original action references. Cite it as a capture-stage experiment on that workload. [Native capture report](capture-native.md)
- **The candidate adapter comparison is complete.** Reduced copying lowered median replay-path wall time by 17.0% with byte-identical output. Establish a new v1 baseline once both added channels are available. Compare equivalent v1 workloads and field sets, then measure capture and loader overhead separately. [Measured adapter experiment](data-03-adapter-performance.md)

## Closure record

- DATA-02 has the reviewed inventory, measured denominators, controlled production evidence, and field dispositions with any remaining scope limits.
- DATA-03 has the complete published archive and fresh-checkout verification, explicit schema and UI decisions, and a passing actual-consumer validation record.
- The unit table and vocabulary handoff has per-match provenance, verified examples, and a record of which consumer version used it. Any corrected derivatives are separately versioned and published.
- Link the plan, approved contract, evidence, and restore commands from the issue handoffs. Record remaining limitations and the responsible owner. Keep work open wherever an acceptance gate still needs evidence or review.
