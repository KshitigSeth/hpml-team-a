# Native capture optimization and Team A contracts

This change selects native packing through the pinned Recoil engine's existing C++ VFS APIs, field-level deltas and bounded reusable serialization buffers. It does not replace the engine executable, alter game simulation, reduce observation frequency, remove team views, or infer queue changes from incomplete event coverage. GPU work and concurrent engine captures are outside this change.

## Acceptance plan

1. Recheck DATA-01 through DATA-05 on GitHub and record the applicable contracts.
2. Add a versioned native binary transport and field deltas with a streaming decoder. Keep legacy and JSON-delta readers available. Reject malformed/truncated records and unsupported fields rather than silently discarding data.
3. Test creation, removal, ID reuse, transfers, visibility loss/reacquisition, missing versus null fields, queue changes, original array ordering, keyframes, file/perspective separation, and exact float32 numeric semantics.
4. Compare current JSON-delta capture, native unit deltas and native field deltas on identical replay sections. Capture an opening section and the existing unit-heavy section, with repeated timing runs. Run serially under the existing 8 GiB/no-swap/1.5-core/idle-I/O controls.
5. Recheck frame coverage, causal state references and all original requested actions. Retain the best measured production mode and report section timing separately from startup/fast-forward.
6. Publish complete benchmark data, measured reports, source/input hashes and restore commands, then verify fresh GitHub retrieval. Existing published artifacts remain immutable.

## Requirement mapping

| Issue | Preserved contract and evidence |
|---|---|
| [DATA-01](https://github.com/Na00s/hpml/issues/1) | Same pinned engine/game/map and independent decode/playback/join measurements; separate output paths; every sampled frame and perspective; explicit section/full-match termination; equivalent canonical records and complete archives. |
| [DATA-02](https://github.com/Na00s/hpml/issues/2) | All currently captured fields, units, queues and presence/unknown representations survive transport. No sampling, quantization or inventory omission is introduced. Existing field-inventory gaps remain explicit. |
| [DATA-03](https://github.com/Na00s/hpml/issues/3) | No cross-perspective cache reuse across frames, no stale properties after visibility loss, and no future observations. The current legacy audit exporter is not a certified player observation. Existing restricted-input guards and visibility tests must still pass; this work does not close the unfinished controlled visibility audit. |
| [DATA-04](https://github.com/Na00s/hpml/issues/4) | Original command/packet indices, recipients, queue modifiers, ordering, frame/phase and F-1 references remain unchanged. This transport change does not invent execution labels, wait labels or completed 2/5 Hz action audits. |
| [DATA-05](https://github.com/Na00s/hpml/issues/5) | Frozen replay selection/splits and existing artifacts remain unchanged. Match/view/window identities stay together. No statistics are fitted on held-out data. Section benchmarks do not count as completed full matches; routine reports omit player identities. |

Native numeric storage preserves finite engine float32 values directly, canonicalizes signed zero consistently with the legacy writer, and retains the legacy JSON-null treatment of nonfinite values. Compatibility checks compare exact canonical float32 representations rather than introducing a numeric tolerance. Presence masks distinguish absent properties from present nulls. This numeric contract is versioned explicitly; model-facing visibility masks and train-only feature fitting remain separate requirements.

The pinned engine already exposes the native packing functions in [LuaVFS.cpp](https://github.com/beyond-all-reason/RecoilEngine/blob/2026.07.04/rts/Lua/LuaVFS.cpp). Each frame batches its numeric values into a single packing call. The engine executable and simulation remain pinned. This avoids decimal formatting in the capture path; moving these small numeric batches to a GPU would add a separate transfer and synchronization path.

## Read, restore and verify

Use the repository's streaming interface for model/data-loader integration:

```python
from state_stream import iter_states  # scripts/ on PYTHONPATH

for observation in iter_states("bar_state_frames.native.bin"):
    # The same decoded audit fields, every frame and every perspective.
    # Apply the separately audited player-observation transformation before training.
    consume(observation)
```

To restore every original benchmark file and verify both part hashes and reconstructed-file hashes:

```bash
python3 scripts/benchmark_capture.py --evidence evidence/capture-native/v2/opening --restore-to runtime/native-restored-opening
python3 scripts/benchmark_capture.py --evidence evidence/capture-native/v2/suite --restore-to runtime/native-restored-suite
```

To expand a native file into conventional JSONL, or join it directly without duplicating the observations:

```bash
python3 scripts/state_stream.py runtime/native-restored-suite/native-field-1/data/bar_state_frames.native.bin runtime/native-expanded.jsonl
python3 scripts/join_state_commands.py --states runtime/native-restored-suite/native-field-1/data/bar_state_frames.native.bin --commands runtime/native-restored-suite/commands.jsonl --startscript runtime/native-restored-suite/player_teams.txt --out runtime/native-paired --end-frame 24299 --state-mode reference
```

Expanded JSONL preserves engine float32 values and the original structure/presence semantics; it does not reproduce the legacy writer's decimal spelling byte for byte. Native input is supported by `iter_states` and reference joins. The existing legacy-only full-match release validators and packager still require expanded JSONL and embedded pairs. The DATA-05 full-match batch remains paused; these section benchmarks neither migrate it nor increase its validated-match count.

For an isolated runtime prepared with the existing verified assets, `prepare_runtime.py --capture-format native-field` selects field deltas; `native` selects whole-unit deltas for the benchmark ablation. Legacy and JSON-delta modes remain explicitly selectable. Output directories must be fresh, with the documented DATA-05 resource controls active before invoking the engine.

Independent verification uses `scripts/verify_native_benchmark.py --evidence ... --restored ... --out ...` inside the same capped service. It restores every published file, checks exact canonical observations across transports and repeats, checks every original requested action and ordered group against the source commands, resolves every state reference, compares diagnostic callbacks, and verifies the recorded capture source hashes against Git history.

To reproduce the unit-heavy comparison using the already verified runtime assets, select fresh destinations:

```bash
systemd-run --user --unit=hpml-native-reproduce-v1 --collect --service-type=exec \
  --property="WorkingDirectory=$PWD" \
  --property=MemoryMax=8G --property=MemorySwapMax=0 \
  --property=CPUQuota=150% --property=Nice=10 --property=IOSchedulingClass=idle \
  --property=OOMScoreAdjust=500 --property=OOMPolicy=stop \
  python3 -u scripts/benchmark_capture.py --native-suite \
  --out output/capture-native/reproduce-v1 --evidence evidence/capture-native/reproduce-v1
```

The driver checks the global capture lock and resource limits, verifies engine/game/map/replay hashes, measures parsing separately, and runs the mirrored order `compact, native, native-field, native-field, native, compact`. Each section covers frames 24000–24299 of replay `cb99b26a95bd6b6b221a22b458cbd856`. Startup and prefix replay occur for every run; they are excluded from the capture-window timer and included in process wall/CPU/RSS measurements. A failure stops the suite. Use `--finalize-only --native-suite` with the same destinations to fix postprocessing without rerunning completed engine captures; accepted results cannot be overwritten.

## Measured results

Select **`native-field`** for the optimized capture path. On the unit-heavy section, median capture time decreased **40.0% (1.67× faster)** relative to the current JSON-delta mode. Raw state size decreased **93.8%**, retaining the same 30 Hz observations and all three perspectives.

| Capture mode | Median capture window | State file, decimal MB | Lossless XZ, decimal MB | Median whole process |
|---|---:|---:|---:|---:|
| Current JSON unit deltas | 32.49 s | 69.28 | 0.970 | 221.80 s |
| Native unit deltas, ablation | 22.39 s | 39.56 | 0.574 | 207.39 s |
| **Native field deltas** | **19.50 s** | **4.28** | **0.406** | **208.88 s** |

These are two repeats per mode on one nonterminal replay section under the same resource quota. The whole process includes initialization and replaying the uncaptured prefix, so its measured reduction is only 5.8% for native field deltas. This is not a measured full-match speedup. The native whole-unit case had a slightly lower process median despite a slower capture window; startup/prefix costs are outside the optimization objective. Serialization time decreased from 16.19 to 7.05 seconds; collection remains substantial (9.18 seconds in the native-field runs).

The opening section, frames 0–59, provides a separate correctness check: 180 observations and eight requested orders. Its single-run capture windows were 0.161 s for JSON deltas, 0.174 s for native unit deltas and 0.185 s for native field deltas. Native packing did not improve that tiny section's capture time. The opening report's native selector describes the fastest native ablation; production selection uses the repeated unit-heavy suite.

All six unit-heavy engine processes exited successfully. The [resource snapshot](../evidence/capture-native/v2/resource-capture-end.json) records the 8 GiB/no-swap/150% CPU controls and zero OOM/OOM-kill events after the final capture. The [test report](../evidence/capture-native/v2/test-results.json) records 132 passing tests with no skips. The [contract report](../evidence/capture-native/v2/contracts.json) verifies all eight frozen DATA-05 inputs and the existing observation collector sources remain unchanged.

The [interrupted first attempt](../evidence/capture-native/v1/interrupted.json) was manually stopped during initialization before any native observation. Its completed baseline and diagnostics are retained separately. The [opening postprocessing fix](../evidence/capture-native/v2/opening/postprocessing-attempt.json) added a separately measured JSONL expansion for the embedded baseline join; completed captures were reused. Neither incident is counted as a native capture result or a completed full match.

The [accepted suite results](../evidence/capture-native/v2/suite/results.json) contain seven exact canonical comparisons, each covering all 900 observations across three perspectives. Both native variants resolve all 958 requested-command pairs and 94 original ordered groups to unchanged observations. The 2 Hz illustration covers 955 requests in 33 batches, excludes three requests whose interval predecessor falls outside the section, and introduces ages of 1–15 frames. The 5 Hz illustration covers all 958 requests in 51 batches with ages of 1–6 frames. Neither illustration assigns wait or execution labels or replaces DATA-04's broader packet-family audit.

The native-field reference join took 0.49 s; the expanded embedded compatibility join took 15.61 s, plus a separately measured expansion. This comparison includes the existing reference-storage optimization and is not an isolated packing speedup. The [complete suite archive index](../evidence/capture-native/v2/suite/release/index.json) contains 57 original files totaling 1,264,428,443 bytes, including every state stream, diagnostics, profiles, settings, metrics, joins, source command records and the replay. Lossless parts and restore/hash-verification commands are published alongside the index.

Fresh GitHub retrieval of commit `05ccd45` restored and SHA-256 verified all **96 opening/suite files, totaling 1,266,074,273 original bytes**. The [opening verification](../evidence/capture-native/v2/verification-opening.json) and [suite verification](../evidence/capture-native/v2/verification-suite.json) also passed observation/repeat comparisons, original-action conservation, diagnostic callback equality, source-reference path/hash checks and capture-source Git hash checks. The [final verification report](../evidence/capture-native/v2/final-verification.json) records these proof hashes, a final 132-test pass with no skips and a repeated check of all eight immutable DATA-05 inputs. All code and complete lossless benchmark data are published on `team-a`.
