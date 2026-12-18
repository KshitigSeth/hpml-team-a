# DATA-06 replay extraction and scaling

The join uses a temporary SQLite index with a 4 MiB page cache. A raw order at frame F still uses exactly F−1 in the issuing player's perspective. The index works across frame chunks in the state stream and accepts the same legacy embedded JSONL and native reference formats as the existing join. The emitted pairs, groups, cadence checks and excluded-command reasons preserve the existing format. The sampled 2 Hz and 5 Hz eligibility rules belong to the [DATA-04 contract](https://github.com/Na00s/hpml/blob/data-04-action-contract/docs/data-04/action_contract.md).

The [local verification](../evidence/data-06/local-join-verification.json) compares a complete DATA-01 legacy capture and a restored full DATA-05 native capture. That evidence measures the join in isolation on the Mac. It also checks that a
tenfold increase in synthetic state rows preserves the join output while avoiding
the old index's memory growth.

## Linux host and assets

Use x86-64 Linux or WSL2 with the pinned Recoil 2026.07.04 Linux build, Python 3.10+, GNU time and coreutils, and systemd with cgroup v2. Use the [pinned engine and archive instructions](data-01/reproduce.md#obtain-and-verify-the-pinned-inputs). The extraction runner verifies the engine executable and game package hashes before playback. The batch preflight validates the Rapid pools. The pilot and benchmark jobs below can share a cache. Per-match writable data directories are isolated.

```bash
python3 scripts/prepare_data06.py pilot \
  --demos runtime/data06/demos --jobs output/person-3/pilot.csv
python3 scripts/prepare_data06.py benchmark \
  --demos runtime/data06/demos --jobs output/person-3/benchmark.csv

python3 scripts/setup_data06_assets.py --jobs output/person-3/pilot.csv
python3 scripts/setup_data06_assets.py --jobs output/person-3/benchmark.csv
```

The [pilot preflight](../evidence/data-06/pilot-preflight.json) verifies the input downloads and decoded metadata. The pilot pins replay `0053bf6abeeb63fae1b5df090612a1e6` and the exact public download. Its header decodes as Recoil 2026.07.04 and BAR `test-31479-433a460` on Great Divide V1. The benchmark restores the same eight short frozen DATA-05 demos from their checksummed release.

## Second-version pilot

This example uses bounded CPU and memory settings for one worker. The per-match engine audit requires both game and map checksum pairs to match and no replay desync. The independent frame and native join audits must pass. The match's predicted unit table is compared with the actual engine export before validation. A mismatch leaves the attempt and an explicit error in the ledger.

The [Google Compute Engine pilot](../evidence/data-06/gcp-pilot.json) validated
the second BAR version on a Linux x86-64 N2 VM. The pregame archive check
completed with zero archive-check warnings. All checksum pairs broadcast by
the original clients agreed for the game package and map. The engine
reported zero desyncs and exported all 587 expected unit definitions. The validation covered 14,248
frames in each captured perspective, and the independent audit verified all
584 requested-order joins. Playback took 237.92 of 247.01 batch seconds under
the single-worker pilot limits.

The following command restores the [pilot shard](../evidence/data-08/raw-expansion-pilot-v1/index.json)
to a fresh directory and verifies all 25 files.

```bash
python3 scripts/restore_data05.py \
  --release evidence/data-08/raw-expansion-pilot-v1 \
  --out runtime/data06/pilot-restore
```

The shard uses the `legacy-audit` observation schema. Use it for replay and
extraction audits. Player-policy training requires the validated V1 producer
and loader handoff.

The [checksum evidence](../evidence/data-06/gcp-checksum-message-scope.json)
records the message origins. The engine compares locally loaded archives with
the replay game data during pregame and emits a direct warning on an archive
check failure. It also prints checksum broadcasts from the original replay.
The runner requires consistent archived checksum pairs and preserves a
conflict in the failure ledger. [Recoil pregame source](https://github.com/beyond-all-reason/RecoilEngine/blob/2026.07.04/rts/Game/PreGame.cpp#L561-L602)

```bash
systemd-run --user --wait --collect --pipe --unit=hpml-data06-pilot \
  -p WorkingDirectory="$PWD" -p MemoryMax=8G -p MemorySwapMax=0 -p CPUQuota=150% -p Nice=10 \
  -p IOSchedulingClass=idle -p OOMScoreAdjust=500 -p OOMPolicy=stop \
  python3 scripts/run_data06.py --workers 1 --jobs output/person-3/pilot.csv \
  --out output/person-3/pilot
```

## Fixed workload at 1, 2, and 4 workers

Start each measurement in a fresh service and directory. Keep the CPU quota, memory cap, device, jobs and asset cache policy fixed across all three runs. The values below are examples for a dedicated 8-vCPU, 32-GiB Linux host. Use a bounded single-worker pilot before a multi-worker run on a shared workstation. Preflight verifies assets before the timer starts. Throughput includes in-run failures and retries. Run additional repetitions in fresh, separately named directories for uncertainty estimates.

```bash
for workers in 1 2 4; do
  systemd-run --user --wait --collect --pipe --unit="hpml-data06-bench-$workers" \
    -p WorkingDirectory="$PWD" -p MemoryMax=24G -p MemorySwapMax=0 -p CPUQuota=600% -p Nice=10 \
    -p IOSchedulingClass=idle -p OOMScoreAdjust=500 -p OOMPolicy=stop \
    python3 scripts/run_data06.py --workers "$workers" --jobs output/person-3/benchmark.csv \
    --out "output/person-3/bench-$workers"
done

python3 scripts/report_data06.py benchmark \
  output/person-3/bench-{1,2,4}/batch-report.json \
  --out output/person-3/scaling.json
```

Compare total playback, decoder and join time with the Lua collection, encoding, writes and flush timings. The batch report has wall throughput, player-hours/day, cgroup CPU time and peak memory, bytes per game, and failed work. The comparison reports speedup and parallel efficiency and checks the byte hashes of stable capture artifacts. The 980-game projection assumes the benchmark workload, host and asset conditions.
For earlier capacity planning, the [historical serial measurements](../evidence/data-06/historical-capacity-estimate.json)
put 980 new runs at about 230 hours and 272 GB of retained raw output on the prior workload.
Playback accounted for 97.5% of time in the timed stages. Replace that estimate
with the measured Linux worker results.

### Measured on Google Compute Engine

The [scaling report](../evidence/data-06/gcp-scaling.json) records the same eight
first-version BAR replays at 1, 2, and 4 workers on one Linux x86-64
N2 VM with 8 vCPUs and 32 GiB RAM. Each run used the 100 GB balanced
persistent disk, a 6-vCPU cgroup quota, a 24 GiB memory cap, and no swap.
Each worker count was measured once. We verified the asset cache before
timing and used the same requested replay speed for every run.

| Workers | Validated games/hour | Validated player-hours/day | CPU-hours/game | Peak memory (GiB) | Mean capture (MiB/game) | Speedup | Efficiency |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 9.55 | 78.07 | 0.146 | 5.76 | 59.41 | 1.00× | 100.0% |
| 2 | 14.26 | 116.53 | 0.163 | 10.26 | 59.41 | 1.49× | 74.6% |
| 4 | 19.19 | 156.84 | 0.176 | 19.02 | 59.41 | 2.01× | 50.2% |

All three runs validated eight of eight games with zero failed attempts
and zero time spent retrying. The byte hashes matched across all three
worker counts for the 13 stable output files per replay.

Playback took 2,832 of 3,014 serial batch seconds (94%). The exporter
recorded 369 seconds collecting observations, 371 seconds encoding
them, and about 3.4 seconds writing them. Decoding and joining took about
61 seconds combined. SpeedMetal took 15.9 minutes in serial playback
and 16.9 minutes in the four-worker run. Its long tail kept the batch
running after the other workers finished. The [per-match timings](../evidence/data-06/gcp-scaling-match-timings.json)
show each replay’s start offset and stage durations.

Four workers gave the highest measured throughput and stayed below the
memory cap. We used that configuration for the first second-version
expansion wave. Applying the benchmark rate to 980 replays of the same
mix gives roughly 51 VM hours. Use the second-version wave to estimate
the actual expansion rate and storage needs.

## Restart proof

In the [VM restart trial](../evidence/data-06/gcp-restart.json), we used the
first two serial-benchmark inputs. We stopped their separate capture service
after the first replay checkpointed and the second entered playback. The
resumed service rehashed and reused the first checkpoint, recorded the
second replay’s interrupted attempt, and ran that replay from the beginning.
All 13 stable output files for each replay matched the uninterrupted
benchmark captures byte for byte.


The [offline restart proof](../evidence/data-06/offline-restart-proof.json)
kills the worker during the real join of a restored full native capture. It
records the interrupted attempt, reruns the frame and action audits, and
matches all 24 output hashes with an uninterrupted run over the same saved
capture. The original engine playback is reused in this test.

```bash
python3 scripts/verify_data06_offline_restart.py --out output/person-3/offline-restart-proof
```

Run the single-worker benchmark once straight through as the comparison. Start the same batch in a fresh directory named `output/person-3/restart`. After one or more completed checkpoints and while another match is writing, stop that service in another terminal with `systemctl --user stop hpml-data06-restart`. Start the same command again with the same batch directory. Then run:

```bash
python3 scripts/report_data06.py restart \
  output/person-3/bench-1/batch-report.json \
  output/person-3/restart/batch-report.json --out output/person-3/restart-proof.json
```

A success checkpoint is atomically saved after validation and hashing. Resume rehashes complete matches and restarts an interrupted match in a new attempt directory from frame zero. Transient timeouts and busy I/O get bounded retries. Asset and validation failures with a reproducible cause remain in the ledger. Earlier attempt logs stay available. A higher `--retries` can extend an exhausted retry budget without changing the workload.

## DATA-08 corpus expansion handoff

The [screened expansion manifest](../evidence/data-06/expansion-jobs-v2.csv)
replaces five candidates whose recorded clients broadcast conflicting game
checksums. We verified the five replacement demo hashes and map catalog
entries. Their archived checksums agreed, and the replacement set preserves
the frozen split counts. The [screening report](../evidence/data-06/expansion-recorded-checksum-preflight.json)
contains both manifest hashes and the replacement IDs. Use the screened
manifest for new batches, with the engine, frame, action and unit-table
validation gates still enabled. [Recoil packet format](https://github.com/beyond-all-reason/RecoilEngine/blob/2026.07.04/rts/Net/Protocol/NetMessageTypes.h#L64-L65)


The [interim expansion shard](../evidence/data-08/raw-expansion-checkpoint-v1/index.json)
contains the pilot and the first four validated production captures. A fresh
restore verified all 125 files by checksum. Together with the frozen
20-match baseline, this checkpoint accounts for 25 validated matches,
7.09 match-hours, and 14.18 player-hours. Its
[quality report](../evidence/data-08/raw-expansion-checkpoint-v1/quality.json)
summarizes frame coverage, decoded-order outcomes, and observed join offsets.
The checksum conflict for Stronghold is recorded in the
[audit evidence](../evidence/data-06/gcp-checksum-message-scope.json).


The [expansion manifest](../evidence/data-06/expansion-jobs.csv) pins all 980 public demos and their whole-match split assignments. The [preflight result](../evidence/data-06/expansion-preflight.json)
records checks on the game, map, replay identity and hashes. The [map catalog check](../evidence/data-06/expansion-map-preflight.json) resolved all 108 versioned map names, including the space-to-underscore filename alias for Sunderance V1.3. After the second-version pilot passes, run manageable batches with the measured worker allocation. This selects standard unit-table matches, preserves whole-match split hashing and excludes the original twenty. Supply the accepted plans and reports to the release owner.

```bash
python3 scripts/prepare_data06.py expansion --offset 0 --limit 25 \
  --demos runtime/data06/demos --jobs output/person-3/expansion-000.csv
python3 scripts/setup_data06_assets.py --jobs output/person-3/expansion-000.csv
```

Run each plan with the measured worker allocation and a fresh batch directory. Advance offsets through the candidate manifest and keep the downloads ledger. After 980 new validations, or the end of the available run time, package the actual results. Publish the versioned artifacts in Git and verify a fresh restore. DATA-08's final training delivery also needs the player-safe observation format and loader acceptance.

```bash
python3 scripts/report_data06.py package output/person-3/expansion-run-* \
  --demos runtime/data06/demos --release evidence/data-08/raw-expansion-v1
python3 scripts/restore_data05.py --release evidence/data-08/raw-expansion-v1 \
  --out runtime/data06/restored
```

The package includes a checksum manifest, stable unit lookup, version and asset pins, original order references, and an explicit shortfall relative to the target. It keeps the original twenty as an immutable release and identifies its index. The new capture outputs are raw audit observations. Player-safe V1 requires verifying the regular producer's visibility channels and the loader before use for policy training.

### Final presentation and submission

- **Measured speedup.** Running the same eight replays on one VM took
  50.2 minutes with one worker and 25.0 minutes with four. That saved
  about 25.2 minutes per batch, or 50%, and increased validated throughput
  from 9.55 to 19.19 games per hour. The stable output files matched byte
  for byte across worker counts. [Benchmark report](../evidence/data-06/gcp-scaling.json)
- **What changed.** Isolated workers replayed independent matches in
  parallel, and saved checkpoints avoided repeating completed work after
  an interruption. The disk-backed SQLite join also reduced peak memory
  by about 86% in the one-million-state-row stress test while preserving
  the joined output. Replay playback accounted for 94% of serial batch
  time. [Join verification](../evidence/data-06/local-join-verification.json)
  [Restart proof](../evidence/data-06/gcp-restart.json)
- **Corpus delivered.** The longer second-version wave validated seven of
  eight replays in about 150 minutes. With the pilot and frozen baseline,
  the published raw corpus contains 28 validated matches, 8.92 match-hours,
  and 17.85 player-hours. The shortfall against 1,000 is 972 games.
  Stronghold was excluded after a conflicting recorded game checksum.
  The published captures use the `legacy-audit` observation schema.
  [Final corpus](../evidence/data-08/raw-expansion-wave-001-v1/index.json)
  [Capacity and failure ledger](../evidence/data-08/raw-expansion-wave-001-v1/capacity-plan.json)
