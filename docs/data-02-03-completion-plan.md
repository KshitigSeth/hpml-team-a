# DATA-02 and DATA-03 completion plan

Owner: David. Branch: `data-02-03-observation-contract`, based on `team-a` at `bfb6bb8`.

Deliver a reviewed inventory of what the exporter captures, a versioned player-observation contract with reproducible evidence, and a match-scoped unit vocabulary that the training loader can consume. Work on the inventory, evidence recovery through a fresh capture, and unit mapping can start together. The training handoff uses small fixtures first and the actual consumer for final acceptance. [DATA-02 issue](https://github.com/Na00s/hpml/issues/2) · [DATA-03 issue](https://github.com/Na00s/hpml/issues/3)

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

**Acceptance.** A reviewer can reproduce coverage from the published full match, tell what the model can observe, explain all applicable omissions and ambiguous queue states, and trace the idle/blocked result to engine-side and player-side evidence. Record the approved field dispositions and consumer acknowledgment before asking for DATA-02 closure.

## 3. Publish and approve the visibility contract

1. Run a fresh, explicitly versioned matched suite. The repository has the earlier verification report, and the original raw archive has not been located. Start with the pinned Recoil build, game/map and overlay inputs, seed 1701, and the shared startup command rule. Save the complete active-player and restricted-spectator traces, manifests, logs, settings, overlay, per-run artifact indexes, validation and comparison outputs, and queue diagnostics. Inspect failures before changing a fixture, keep the original evidence immutable, and use a new run directory for each attempt. [Runner and reproduction details](data-03-controlled-suite.md)

   ```bash
   python3 scripts/run_controlled_suite.py \
     --engine runtime/engine --assets runtime/data \
     --out output/data-03/observation-contract-matched-v1 --seed 1701
   ```

2. Rerun `validate_controlled_visibility.py` for both perspectives from each saved probe JSONL and `infolog.txt`, and run `compare_controlled_perspectives.py` on the two restored run directories. Confirm that both runs reach all 11 expected checkpoints, cover the expected 1,111 frames and preserve the controlled world and startup-command comparisons. Rerun the queue diagnostic from the same two directories via `diagnose_controlled_queues.diagnose`, as the suite runner does. Treat an unmatched world or command state as inconclusive for API equivalence. Record any intentional new scope in its own fixture or version.
3. Walk the active-player UI through the matched checkpoints and record what a player can actually see for each proposed field. Review LOS and radar transitions, allied-only detection, masked health and resources, hidden destruction, reacquisition, and stale positions. Use the engine-provided radar position and report the uncertainty bound as unavailable where the API provides none. Decide whether typed radar or contact continuity across transitions is justified, when a contact token resets, how memory ages or expires, and what counts as observable death. Verify any newly included rule with a controlled fixture, or explicitly mask the field in the approved scope.
4. Freeze a versioned observation schema only after those decisions are recorded. Document relation-by-detection allowlists, per-property availability and timestamps, own-queue/resource policy, and reset boundaries. Keep audit truth isolated from feature inputs. Verify that mutating privileged or future data leaves current player outputs unchanged, and that unknown values remain masked through normalization and history construction.
5. Commit the complete lossless capture bundle and checksums. If GitHub file limits require parts, document their ordering, checksum commands, and exact reassembly. From a fresh checkout of the published commit, verify every reconstructed file against the artifact indexes and rerun both validators, the comparator, and queue diagnostics. Record the commit, archive hash, restore and validation commands, and results. Keep artificial fixture data outside training manifests. [Current bundle builder](../scripts/controlled_artifacts.py)

**Acceptance.** A teammate can retrieve the full capture and reproduce the validation results. The supervisor and consumers record their agreement on the UI boundary and schema decisions. Run the consumer checks in Section 5 before recording schema approval or asking for DATA-03 closure.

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
| Person 4, training | Versioned schema and golden input/output fixtures, stable unit lookup, and explicit excluded fields | Run the actual preprocessing, normalization, and history path. Verify mask and age preservation, held-out isolation, past-only frames, and resets between matches, perspectives and episodes. |

Provide a minimal fixture bundle early so the other lanes can start in parallel. For the final consumer test, vary privileged payload and future frames independently, test valid zero versus missing, check cap-hit queue handling, and switch match/perspective with overlapping raw IDs. Compare produced features and histories against golden outputs. Check that changing validation/test inputs leaves fitted training statistics unchanged. Keep one pinned real-path run and a compact reproducible test with version IDs, input hashes, commands, and results. If the production consumer is still pending, keep that acceptance gate open and record which tests have passed against the fixture harness.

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
- **This branch's performance evidence will come from its own controlled comparison.** Field discovery, visibility approval, unit-ID correction, and archive publication are correctness or reproducibility work. A profile can justify reporting that a candidate improvement was immaterial. Attribute loader throughput to the measured loader path and identify any transfer, training or inference results as downstream measurements from the relevant owners.

## Closure record

- DATA-02 has the reviewed inventory, measured denominators, controlled production evidence, and field dispositions with any remaining scope limits.
- DATA-03 has the complete published archive and fresh-checkout verification, explicit schema and UI decisions, and a passing actual-consumer validation record.
- The unit table and vocabulary handoff has per-match provenance, verified examples, and a record of which consumer version used it. Any corrected derivatives are separately versioned and published.
- Link the plan, approved contract, evidence, and restore commands from the issue handoffs. Record remaining limitations and the responsible owner. Keep work open wherever an acceptance gate still needs evidence or review.
