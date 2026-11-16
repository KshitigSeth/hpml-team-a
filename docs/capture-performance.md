# Capture performance

This work is separate from the paused 20-match DATA-05 batch. Existing published captures and their restore paths are unchanged. The optimized paths are explicit options; the legacy format remains the default for existing callers.

## Implementation

`prepare_runtime.py --capture-format compact` enables a lossless `bar-state-delta-v2` stream. It retains every 30 Hz observation, every team perspective, original unit ordering, all captured properties, queue contents and the distinction between absent fields and JSON null. It shares unit property queries within a frame, encodes changed unit records with fixed columns and presence masks, emits order/removal changes, and periodically starts an independent keyframe. Caches expire or update every frame; no visibility information is carried across perspectives. This preserves the existing legacy observation contract, including its separately documented DATA-03 limitations.

Compact capture buffers writes and flushes every 300 captured frames; final close flushes the remainder. A forced termination can lose buffered tail data, so existing coverage/completion gates still apply. Diagnostics follow the same buffered protocol. Legacy callers retain their previous per-frame flushing default.

`join_state_commands.py --state-mode reference` stores `[view_team, state_frame]` references and ordered actions, with a checksummed source path in `pairing_summary.json`. It supports both compact and legacy observations. The default embedded format remains available. This reduces pairing size and processing after playback; it does not itself accelerate engine playback.

Restore compact observations to ordinary JSONL when needed:

```bash
python3 scripts/state_stream.py INPUT.compact.jsonl OUTPUT.jsonl
```

Both input and output can use `.gz`. Expansion restores the exact parsed observations; it does not reproduce legacy whitespace or number spelling. Archive restoration separately verifies the exact original bytes of every committed benchmark deliverable.

Compact capture performs an initial Lua garbage collection and bounded incremental work at subsequent frames, collecting fully if the heap grows 64 MiB above the starting level. The benchmark applies this same policy to every variant and measures collection time separately. The initial version-1 attempt hit Recoil's internal 1.5 GiB Lua allocation ceiling after fast-forwarding; it is retained as a failed attempt. The revised benchmark uses explicit collection without raising either the engine allocation ceiling or the OS memory limit.

The preliminary version-2 baseline completed after the collection fix. That suite was stopped to correct timestamp preservation: the pinned engine uses float32 arithmetic, so format v2 stores each original timestamp explicitly instead of recomputing it in Python. Version 3 is the definitive benchmark suite. Integral float-encoded presence masks are accepted without changing their meaning.

## Benchmark protocol

The benchmark uses Full Metal Plate replay `cb99b26a95bd6b6b221a22b458cbd856`, frames 24000–24299 inclusive: 300 simulation frames, or ten seconds. It fast-forwards the earlier replay without this exporter's snapshot work. It retains the normal engine/game widgets in all modes. The order is legacy, compact, control, control, compact, legacy. The control disables this exporter, giving a measured engine/other-widget reference. Window timing excludes startup and prefix replay; whole-process timings are also saved. Both capture variants use the same profiling instrumentation.

The definitive version-3 follow-up reuses the baseline and control recordings from the completed version-2 timing suite. It verifies identical legacy widget/common source files and section bounds, and records each reused path. The two corrected compact-format captures are new. Baseline/control timing therefore comes from the earlier suite; host-load changes between suites remain a limitation. The command below runs all six cases fresh when no reuse option is supplied.

Only one engine or heavy processing stage runs at a time. The benchmark must run in a user service with `MemoryMax=8G`, `MemorySwapMax=0`, `CPUQuota=150%`, `Nice=10`, idle I/O and `OOMScoreAdjust=500`, using the same resource guard and global capture lock as DATA-05. It stops at a failure. No full-match batch is resumed.

```bash
python3 -u scripts/benchmark_capture.py \
  --start-frame 24000 --frames 300 --repetitions 2
```

Run that command inside the documented limited user service, using fresh versioned output/evidence paths for replacements. Required runtime engine, game, maps and demo assets are the same pinned inputs as DATA-05. The driver checks replay and engine hashes and each engine's runtime compatibility evidence.

The driver requires exact parsed observation equality across both baseline/compact pairs and across baseline repetitions, checks every section frame/perspective, and resolves every reference pair/group against the source observations. It measures capture-window phases, total process time, raw and losslessly compressed sizes, and embedded/reference join time. A short-section result does not establish full-match, GPU or parallel speedups.

## Published benchmark files

After a successful benchmark, `evidence/capture-benchmark/v3/` contains the source manifest, run measurements, comparisons and lossless archive parts. They include the complete baseline/compact sections, profiles, diagnostic records, original replay and both pairing representations. Raw engine logs and identifying decoded startscripts remain local.

```bash
python3 scripts/benchmark_capture.py --restore-to output/capture-benchmark/restored-v3
```

This restores and checks compressed-part, decompressed-part and original-file SHA-256 values and sizes, refusing to overwrite changed local files. Publication and a fresh retrieval check are required before reporting benchmark artifacts delivered.

If all captures finished but offline verification was interrupted, rerun it with `--finalize-only` in the same limited service. This reuses the saved captures and refuses to replace accepted `results.json` evidence.

## Measured results

The two-repeat, 300-frame Full Metal Plate section passed exact parsed-observation comparisons, including original timestamps and unit ordering. Every reference resolved to its original state: 958 command pairs and 94 action groups. See [results](../evidence/capture-benchmark/v3/results.json), [exact file-size summary](../evidence/capture-benchmark/v3/measured-summary.json), and [run provenance](../evidence/capture-benchmark/v3/manifest.json).

| Measurement | Baseline | Optimized |
|---|---:|---:|
| Median capture window | 77.24 s | 31.34 s |
| Raw state file | 528.49 MB | 69.28 MB |
| State file, lossless XZ | 1.42 MB | 0.97 MB |
| Pair/group generation | 16.64 s | 0.68 s |
| Paired JSONL outputs | 690.11 MB | 1.24 MB |

Sizes use decimal MB. The measured window is 2.46 times faster and raw state output is 86.9% smaller. These are section results under a 1.5-core quota, not a demonstrated full-match speedup. Baseline/control recordings were reused as described above. Serialization remains the largest measured exporter phase: median 46.96 s became 16.17 s; observation collection became 7.70 s from 10.70 s. Lua byte counters have float32 rounding, so the size table uses exact archived original-file lengths.

The complete 48 original benchmark files are losslessly archived under the release directory. The test suite passed 125 tests with no skips. The full 20-match batch remains paused.

[Fresh GitHub retrieval verification](../evidence/capture-benchmark/v3/remote-verification.json) passed against data commit `ae78e697597165bcf6c066da2a1d54e7e3d552a8`: all 48 originals (1,892,202,974 bytes) restored with exact SHA-256 verification, both section comparisons repeated successfully, and all 958 pair/94 group references resolved correctly. The 58 content-addressed archive parts occupy 4,996,532 bytes in Git. This verification checks the published data and source hashes; it does not rerun engine timing.

To repeat the retrieval audit from a fresh checkout, run this command inside the same limited user service:

```bash
python3 scripts/verify_capture_benchmark.py \
  --restored runtime/capture-benchmark-restored-v3 \
  --out runtime/capture-benchmark-verification-v3.json
```
