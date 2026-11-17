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
