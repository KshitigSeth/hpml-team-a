# Fresh native twenty-match release

This version recaptures every match in the frozen first twenty from frame zero with `native-field`, including the match previously reused from DATA-01. It preserves the existing engine/game/map pins, 30 Hz observations, all perspectives, original requested commands, F-1 frame/phase alignment and whole-match splits. Earlier published releases remain immutable historical artifacts. Old generated local capture/restore files were deleted as recorded in `cleanup.json`; source replay downloads and shared assets were retained.

Completion is established by twenty versioned publication manifests, `release/index.json`, `training-statistics.json`, `corpus-summary.json`, `stages.csv`, actual history-boundary checks, and `remote-verification.json`. An individual capture counts only after actual GameOver, independent endpoint/frame coverage, compatibility and original-action/reference audits, and a successful GitHub push. The raw exporter remains a legacy audit subset, not certified DATA-03 player-policy input.

## Run safely

Only one engine or heavy postprocessing stage runs at once. The script checks its real cgroup limits and the shared capture lock; it stops after a failed match and never reuses an old capture. A restart can retain already published captures from this version, with remote checkpoint verification, but cannot overwrite an incomplete run.

```bash
systemd-run --user --unit=hpml-data05-native-v1 --collect --service-type=exec \
  --property="WorkingDirectory=$PWD" \
  --property=MemoryMax=8G --property=MemorySwapMax=0 --property=CPUQuota=300% \
  --property=Nice=10 --property=IOSchedulingClass=idle \
  --property=OOMScoreAdjust=500 --property=OOMPolicy=stop \
  --property="StandardOutput=append:$PWD/output/data-05/native-v1.driver.log" \
  --property=StandardError=inherit python3 -u scripts/run_data05_native.py
```

Working data: `output/data-05/native-v1/runs/REPLAY_ID`. Each validated match is losslessly archived, committed and pushed before the next engine starts. The native transport file, original command/packet records, state references, diagnostics, settings, profile, stage measurements, manifests and independent audits are all included. Full native states remain in Git as ordinary bounded XZ parts; no LFS service is needed.

The user authorized higher CPU limits during the second capture. The first two captures retain their original 150% quota; subsequent captures and verification may use up to 300%. The 8 GiB memory cap, zero job swap, nice 10, idle I/O and single worker remain. `resource-review.json` records the Windows/WSL headroom check. A completed, validated native capture can resume analysis/publication after a between-match service restart; the engine is not replayed.

## Restore and use

An individual checkpoint can be restored before the final twenty-match index exists:

```bash
python3 scripts/restore_data05.py --release evidence/data-05/native-v1/release --match REPLAY_ID --out runtime/native-restored
python3 scripts/state_stream.py runtime/native-restored/REPLAY_ID/data/bar_state_frames.native.bin runtime/full-match-expanded.jsonl
```

The restoration command verifies each compressed part, each decompressed part, and the complete original file's size/SHA-256. Native observations can also be streamed directly using `state_stream.iter_states`, preserving float32 engine values, array order and property presence/null masks. Reference rows use `[view_team, state_frame]`; `paired/pairing_summary.json` identifies the exact state source path and SHA-256. No observation is duplicated into every action row. Expansion is optional and can be very large.

After all twenty captures, the driver publishes aggregate train-only statistics and corpus/stage/history reports. It then clones the release from GitHub, restores every file, reruns full coverage/reference/action audits, reproduces statistics from raw observations and verifies histories stay within the frozen match/split. Verification runs under the same limits and is published only after success.
