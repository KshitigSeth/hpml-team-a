# DATA-02 and DATA-03 contract review

## DATA-02 field evidence

The active-player factory comparison tracked one allied and one enemy factory in LOS, each with three build orders verified by synchronized audit. The allied API returned the ordered factory queue, its count, and current build progress. The enemy API omitted these fields even in LOS. It still returned a false stunned flag and zero paralysis in this case. The proposed policy keeps production fields own-only pending review. [Field review catalog](../schemas/observation_field_review_v1.json) · [Measured field coverage](../evidence/data-02/observation-field-review-v1/field-audit.json)

Each of the 1,111 player snapshots returned all nine economy fields per resource for the own and allied teams, while the enemy fields were absent. Own current balances sometimes changed on adjacent frames. Observed own pull and expense changes occurred at frames 241, 271, 361, and 391. The pinned team handler resets accounting on its slow-update schedule. Capture cadence and accounting cadence describe different stages, and unchanged samples alone cannot establish refresh frequency. The candidate policy continues to expose only own resources. [Pinned team handler](https://github.com/beyond-all-reason/RecoilEngine/blob/2026.07.04/rts/Sim/Misc/TeamHandler.cpp#L129-L143) · [Pinned resource API](https://github.com/beyond-all-reason/RecoilEngine/blob/2026.07.04/rts/Lua/LuaSyncedRead.cpp#L1717-L1769)

The machine-readable review records legacy perspective and terminal denominators, own-queue applicability and non-own omissions, measured API scope, and a disposition for each legacy omission. The broader combat, terrain, feature, projectile, and transport candidates remain outside the proposed schema pending targeted validation. [Raw field scope archive](../evidence/data-02/observation-field-review-v1/production-field-scope.tar.gz)

```bash
field=evidence/data-02/observation-field-review-v1
sha256sum --check "$field/SHA256SUMS"
work=$(mktemp -d /tmp/hpml-data02-review.XXXXXX)
tar -xzf "$field/production-field-scope.tar.gz" -C "$work"
python3 scripts/audit_observation_fields.py --log "$work/data/infolog.txt" \
  --probe "$work/data/data03_restricted_view.jsonl" > "$work/field-audit.json"
cmp "$work/field-audit.json" "$field/field-audit.json"
```

## DATA-03 rendered player boundary

The rendered fixture captured 11 checkpoints using the active-player camera and HUD with scripted audit messages suppressed. The active-player API stream was byte-identical to the published headless active-player stream. The renderer sampled the first displayed frame at or after each requested frame and records both frame numbers. [Complete rendered archive](../evidence/data-03/rendered-ui-review-v1/active-player-ui.tar.gz) · [Frame accounting](../evidence/data-03/rendered-ui-review-v1/verification.json)

| Checkpoint | Review observation |
|---|---|
| 180, LOS with a scripted enemy-health change | The enemy appears in the world with the opponent's label. The captured view includes the own selected unit and own economy panels. Additional tooltip or selection interactions would be required to settle how individual enemy properties are shown. |
| 240, radar only | The enemy is represented by a contact marker without the LOS unit label. The scoped API reports one radar-only contact. |
| 361, radar loss | The contact marker clears and the probe reports zero radar-only contacts. Last-seen state remains an explicit model memory policy. |
| 723, outside-vision destruction | The normal HUD displays **Enemy Commander Destroyed** while the probe reports zero enemy units in LOS and zero radar-only contacts. The announcement supplies no contact token or position in the displayed text. |
| 935 and 1021, allied vision control and intervention | The unit is absent in the control and visible after the allied sensor intervention. The two screenshots use different camera targets, and the accompanying probe confirms the change from zero to one enemy LOS unit. |

The commander announcement is an observable UI channel missing from this raw probe. Keep it outside the candidate input until the team agrees how to represent its provenance and timing. In particular, the announcement should never trigger an inferred death for a specific remembered contact. The screenshots establish a bounded player-facing review. Exact property and tooltip behavior still needs sign-off.

```bash
ui=evidence/data-03/rendered-ui-review-v1
sha256sum --check "$ui/SHA256SUMS"
work=$(mktemp -d /tmp/hpml-data03-ui.XXXXXX)
tar -xzf "$ui/active-player-ui.tar.gz" -C "$work"
python3 scripts/validate_rendered_visibility.py "$work" > "$work/verification.json"
cmp "$work/verification.json" "$ui/verification.json"
```

To rerun the rendered fixture, prepare the opt-in sandbox and launch `spring` on a graphical host with SDL and OpenAL available. The audit log remains separate from the automated headless suite.

```bash
root=$PWD
run="$root/output/data-03/active-ui-reproduction"
python3 scripts/prepare_controlled_visibility.py --engine runtime/engine --assets runtime/data \
  --out "$run" --perspective active_player --seed 1701 --ui-review
(
  cd "$run/data"
  "$root/runtime/engine/spring" --window --write-dir "$PWD" \
    --isolation-dir "$PWD" --only-local "$run/startscript.txt"
)
python3 scripts/validate_rendered_visibility.py "$run"
```

## Candidate contract and consumer handoff

Candidate `data03-candidate-0.3` masks radar-only relation and resets contact tokens at LOS/radar boundaries. In 0.2 the typed flag could preserve a previous LOS token and a raw team value could change the emitted relation despite masked feature values. The opt-in 0.3 derivative makes both output properties independent of those suppressed inputs. It preserves causal LOS memory and player-scoped radar coordinates. The 0.2 baseline remains available for byte-for-byte reproduction. [Candidate contract](../schemas/data03_candidate_03.json)

Candidate 0.3 passed both sets of 11 controlled checkpoints and independently verified the complete 6,501-frame restricted replay derivative. The replay trace contained 101,786 current contacts and yielded 2,039 memory records. The controlled fixture exercised radar. The replay slice contained no radar-only records. [Controlled checks](../evidence/data-03/candidate-03-validation-v1/player.json) · [Replay derivative](../evidence/data-03/candidate-03-validation-v1/replay-observations.jsonl.gz)

Team B's real `FeatureSpec` at `2fc34f4` encoded two units and 21 observed resource features on its legacy positive control. Feeding it the candidate records directly at frames 120, 240, and 360 produced zero units, zero observed resource features, and no frame for all three. The current consumer expects legacy unit and resource objects. Person 4 needs a version-aware ingestion path that preserves candidate status, age, frame, and match-scoped unit IDs before the history acceptance test can run. [Normalizer audit](../evidence/data-03/candidate-03-validation-v1/team-b-consumer-audit.json) · [Team B revision](https://github.com/Na00s/hpml/commit/2fc34f4)

```bash
candidate=evidence/data-03/candidate-03-validation-v1
benchmark=evidence/data-03/adapter-performance-v1
sha256sum --check "$candidate/SHA256SUMS"
sha256sum --check "$benchmark/SHA256SUMS"
work=$(mktemp -d /tmp/hpml-data03-derivative.XXXXXX)
gzip -dc "$benchmark/restricted-replay.jsonl.gz" > "$work/probe.jsonl"
gzip -dc "$candidate/replay-observations.jsonl.gz" > "$work/observations.jsonl"
python3 scripts/validate_player_observations.py --probe "$work/probe.jsonl" \
  --observations "$work/observations.jsonl" --out "$work/replay-validation.json"
cmp "$work/replay-validation.json" "$candidate/replay-validation.json"
```

For the downstream audit, supply a checkout of `team-b/data05-rerun` at `2fc34f4` and Python with NumPy. The script runs the real feature normalizer on the original legacy fixture and on three restricted candidate records. It uses the previously published matched active-player probe and retains the tested normalizer's source hash.

```bash
work=$(mktemp -d /tmp/hpml-data03-consumer.XXXXXX)
python3 scripts/verify_controlled_bundle.py \
  evidence/data-03/observation-contract-v1/controlled-suite-results.tar.gz --out "$work/matched"
python3 scripts/audit_team_b_observation_contract.py "$work/matched/player/data/data03_restricted_view.jsonl" \
  --team-b-root /path/to/team-b-checkout
```

DATA-02 still needs acceptance of the field dispositions. DATA-03 needs the property-level UI decisions and a passing production-loader check. The matched unit tables are ready for a versioned train-only refit in the consumer lane. Second-version engine validation follows the extraction pilot. [Plan and ownership](data-02-03-completion-plan.md) · [Measured performance loop](data-03-adapter-performance.md)
