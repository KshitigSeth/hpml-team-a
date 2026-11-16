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
