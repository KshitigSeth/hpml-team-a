# DATA-07: storage formats and the history sampler

Issue [#7](https://github.com/Na00s/hpml/issues/7). This is a sample-sized study, not the full ticket: five of the frozen twenty DATA-05 matches, measured on one laptop. The loader was not run inside Team B's training loop. [What is not done](#what-is-not-done) lists every gap.

## Result

- **Layout.** Tensor shards cut into zstd-compressed chunks are the smallest layout and the fastest to read straight through: 21.9 MiB for five matches against 157.7 MiB for the published native stream, and 480,949 snapshots per second against 5,879.
- **Random windows.** Raw `.npy` shards are the fastest for random history windows, and the zstd chunks reach 69% to 85% of that speed at H=32 and H=128 while taking one seventeenth of the disk.
- **Read path.** Reading a window as one slice instead of frame by frame doubles raw `.npy` throughput at H=32 and H=128.
- **Workers.** Loader worker processes scale to 10,074 windows per second at eight workers, but only when the batch stays in the worker. Sending batches back through a pipe caps throughput near 2,000, below the 2,658 of a loader with no workers.
- **Sampling.** Drawing a match first, then a window, cuts the largest match's share of training draws from 16.5% to 7.6% on the fourteen training matches.
- **Correctness.** Every layout rebuilds all 241,104 source snapshots exactly, and every layout returns byte-identical batches for the same schedule.

Recommended default: zstd-chunked shards, slice reads, match-and-phase-balanced sampling, and a loader in the training process until a shared-memory hand-off is measured.

## What was compared

All layouts hold the same `legacy-audit` observations from the DATA-05 `native-v1` release. The raw 30 Hz captures are untouched; everything here is a derivative that can be regenerated.

| Layout | What it is | Random access |
|---|---|---|
| `native` | The published delta stream, keyframe every 300 frames | No; decode from the start |
| `jsonl` | Expanded snapshots, one line per frame and view, with a byte-offset index | Yes, by line |
| `jsonl-zst` | The same text in one zstd stream | No |
| `parquet` | A frame table and a unit table, zstd, 16,384-row groups | Yes, by row group |
| `npy` | One uncompressed array per column, memory mapped | Yes, by slice |
| `czst` | The same columns in 128-frame chunks, each zstd level 3 | Yes, by chunk |
| `czst-shuf` | `czst` with the bytes of each column transposed first | Yes, by chunk |

The sample is three training matches, one validation match and one test match: 241,104 snapshots and 6,754,141 unit rows across all three perspectives.

## Storage and sequential reads

| Layout | Size, MiB | Convert, s | Convert peak memory, MiB | Sequential snapshots/s | Read peak memory, MiB |
|---|---:|---:|---:|---:|---:|
| `jsonl` | 2,242.1 | 41.7 | 59 | 4,924 | 38 |
| `npy` | 366.4 | 43.4 | 368 | 167,982 | 156 |
| `native` (published) | 157.7 | n/a | n/a | 5,879 | 43 |
| `parquet` | 53.0 | 46.4 | 540 | 281,800 | 176 |
| `jsonl-zst` | 40.1 | 41.1 | 52 | 5,072 | 49 |
| `czst-shuf` | 23.6 | 44.3 | 394 | 267,387 | 108 |
| `czst` | 21.9 | 43.2 | 384 | 480,949 | 136 |

- Sizes and conversion times are totals for the five matches. Conversion time includes decoding the native stream, which is about 41 of the seconds in every row.
- Sequential speed is the median of three runs; each run decodes every snapshot into arrays in a fresh process.
- The published XZ parts of the same five native files total 12.4 MiB. XZ remains the right choice for the archive; it has no random access.
- Byte shuffling made the chunks 8% larger and 44% slower to read. It is kept only as a measured negative result.

![Storage size](../evidence/data-07/sample-v1/plots/size.png)

## Random history windows

Each cell is windows per second for 1,024 windows (32 batches of 32), median of three runs, on one process. The schedule is fixed by seed, and the SHA-256 of the collated batches is the same for every layout at each history length.

| H | `jsonl` | `parquet` | `npy`, frame by frame | `czst`, slice | `npy`, slice |
|---:|---:|---:|---:|---:|---:|
| 1 | 2,419 | 1,417 | 18,345 | 4,195 | 13,969 |
| 8 | 376 | 1,254 | 3,199 | 3,023 | 5,920 |
| 32 | 96 | 755 | 1,165 | 1,636 | 2,374 |
| 128 | 25 | 303 | 315 | 588 | 689 |

Stored bytes read per window, in KiB. This is the part a cold disk cache would add to the times above.

| H | `jsonl` | `parquet` | `czst` | `npy`, slice |
|---:|---:|---:|---:|---:|
| 1 | 13.7 | 32.0 | 12.7 | 2.0 |
| 8 | 109.8 | 32.6 | 13.2 | 15.7 |
| 32 | 439.1 | 34.8 | 16.0 | 62.9 |
| 128 | 1,755.5 | 43.3 | 25.2 | 251.3 |

- At H=128, raw `.npy` with slice reads is 28 times faster than indexed JSONL, and the zstd chunks are 24 times faster.
- The zstd chunks read one tenth of the bytes that raw `.npy` reads at H=128. On a cold or slow disk that gap would favour the chunks; this study did not measure a cold cache.
- The two layouts without an index decode from the start of the match for every window: 1.03 windows per second for `native` and 0.69 for `jsonl-zst` at H=8 (16 windows, one run).
- Peak memory at H=128 was between 477 and 679 MiB for every layout, dominated by the padded batch.

![Random-window read speed](../evidence/data-07/sample-v1/plots/random_windows.png)

## Loader workers

H=32, batch 64, 16,384 windows, raw `.npy` shards with slice reads, median of three runs. Process start-up is included.

| Workers | Batches sent back to the parent, windows/s | Batches kept in the worker, windows/s |
|---:|---:|---:|
| 0 (in process) | 2,658 | n/a |
| 1 | 1,295 | 2,510 |
| 2 | 2,013 | 4,833 |
| 4 | 2,156 | 8,176 |
| 8 | 1,928 | 10,074 |

- Building batches scales with workers: 4.0 times from one worker to eight.
- Returning each padded batch to the parent through Python's pickling removes the gain. The transfer, not the reading, is the bottleneck.
- Worker count did not change the batches: every worker setting produced the same batch hashes.
- Batch size at four workers showed no consistent effect (1,131 to 2,212 windows per second for batch 16 to 256).
- A shared-memory hand-off, which is what a PyTorch `DataLoader` uses for tensors, should recover the scaling. That was not measured here.

![Loader throughput by worker count](../evidence/data-07/sample-v1/plots/loader_workers.png)

## The sampler

`scripts/data07_sampler.py` indexes windows from the frozen DATA-05 manifest and builds seeded schedules.

- **Windows.** A window is the last H observations before a decision frame, for H of 1, 8, 32 or 128. The decision cadence is every 15 frames (2 Hz) and the observation cadence is every frame (30 Hz); both are parameters.
- **Boundaries.** A window never leaves its match, its player view or its split, never starts before frame 0 and never reaches the terminal frame. A match shorter than the history yields nothing; nothing is padded across matches.
- **Agreement with DATA-05.** The index reuses `split_replays.history_windows`, and its per-match counts equal the 80 entries of the DATA-05 boundary report, 174,046 windows in total.
- **Determinism.** A schedule is a pure function of seed, epoch and strategy. Workers take batches by batch number, so the union over workers is the single-loader schedule and a restart from any batch reproduces the rest.
- **Masks.** Own units expose every captured field. Other units expose position only, and their remaining fields are zeroed after normalization so they cannot be read by ignoring the mask. Padding rows carry ID -1.
- **Empty sets.** The exporter writes `{}` for no units and for an empty queue. The loader turns the first into zero rows and keeps an empty queue, an absent queue and a queue list as three distinct states.
- **Normalization.** The train-only moments from the DATA-05 release are applied as `(x - mean) / scale`, with scale 1 for constant features.

### Which matches dominate

Fourteen training matches, 200 batches of 64, H=32. The longest training match has 5.8 times the frames of the shortest.

| Strategy | Largest match share | Effective matches | Distinct matches per batch |
|---|---:|---:|---:|
| Every window equally likely | 16.5% | 10.9 | 13.4 |
| Match balanced | 7.5% | 14.0 | 13.9 |
| Match and phase balanced | 7.6% | 14.0 | 13.8 |

An even share would be 7.1%. Phase is an equal third of each match's own length, as in the DATA-05 statistics.

![Largest match share by strategy](../evidence/data-07/sample-v1/plots/sampling_balance.png)

### Overlap between windows

With a decision every 15 frames, longer histories reuse the same observations.

| H | Share of a window shared with the next | Times each observation is used per epoch | Draws overlapping one of the previous 8 batches |
|---:|---:|---:|---:|
| 1 | 0% | 1.0 | 0.0% |
| 8 | 0% | 1.0 | 0.0% |
| 32 | 53.1% | 2.1 | 3.1% |
| 128 | 88.3% | 8.5 | 11.8% |

The last column is for the uniform strategy; the balanced strategies reach 15.2% to 15.7% at H=128 because they draw with replacement. Windows at H=128 are therefore far from independent examples.

### How much consecutive frames repeat

In the five sample matches, 77.1% of unit rows are identical to the same unit's row one frame earlier, and 74.0% are identical to the row 15 frames earlier. Only 1.9% of frames are unchanged for every unit. This is why the chunked layout compresses 16.7 times, and it suggests that H=128 at 30 Hz spends most of its input on repeated rows. Whether a coarser observation cadence loses accuracy needs a paired training run, which was not done.

## Reproduce

Requires Python 3.10 or newer with `numpy`, `pyarrow`, `zstandard` and `matplotlib`. Run from the repository root.

```bash
for m in b2b2b16ae0eaaba8b65de4a93a044d40 e680b26a14e52b68c49dcb3a3abce6e8 \
         0826b26a1a437409a7511c93f6d6e253 beb5b16aa654fd087da54b7ebcb973f7 \
         326cb16ab00eda55152b7a10a7e5433b; do
  python3 scripts/restore_data05.py --release evidence/data-05/native-v1/release \
    --match $m --out runtime/data07/restored
done
python3 scripts/data07_benchmark.py run --restored runtime/data07/restored \
  --derived runtime/data07/derived --out evidence/data-07/sample-v1
python3 scripts/data07_plots.py evidence/data-07/sample-v1
python3 -m unittest discover -s tests -p 'test_data07.py'
```

The benchmark converts every layout, checks each column layout against the source snapshot by snapshot, and stops if any layout returns a different batch. It takes about 40 minutes on the laptop used here and needs about 3 GiB of disk, mostly for the expanded JSONL. An interrupted run resumes from its saved measurements.

### The published sample shards

The zstd-chunked shards for the five matches are committed under [`evidence/data-07/sample-v1/shards/czst`](../evidence/data-07/sample-v1/shards/czst) (21.9 MiB). Their file hashes are in the `conversion` rows of [`results.json`](../evidence/data-07/sample-v1/results.json). To verify them against the restored captures:

```bash
python3 scripts/data07_store.py --check --layout czst \
  --restored runtime/data07/restored --out evidence/data-07/sample-v1/shards \
  --match b2b2b16ae0eaaba8b65de4a93a044d40 --match e680b26a14e52b68c49dcb3a3abce6e8 \
  --match 0826b26a1a437409a7511c93f6d6e253 --match beb5b16aa654fd087da54b7ebcb973f7 \
  --match 326cb16ab00eda55152b7a10a7e5433b
```

To load a batch from them:

```python
import sys; sys.path.insert(0, 'scripts')
import data07_sampler as s
matches = s.load_manifest(replay_ids=['b2b2b16ae0eaaba8b65de4a93a044d40', 'e680b26a14e52b68c49dcb3a3abce6e8',
                                      '0826b26a1a437409a7511c93f6d6e253'])
index = s.WindowIndex(matches, history=32, split='train')
loader = s.Loader(index, 'czst', 'evidence/data-07/sample-v1/shards', normalizer=s.Normalizer(), block=True)
plan = s.schedule(index, seed=7, epoch=0, batch_size=64, strategy='match_phase_balanced', batches=100)
batch = loader.batch(plan[0])   # dict of arrays; batch['units'] is [64, 32, U, 9]
```

The other layouts are not committed. They are regenerated by the benchmark command, and the hashes of every generated file are recorded in `results.json`.

## Trial: orders beside the chunks

Team B trains from order rows, so a hand-off needs each order's snapshot. Today `scripts/data05_join.py` on `team-b/consolidated` replays the native stream and writes every order row with its full state as gzipped JSONL. `scripts/data07_join_trial.py` compares that with keeping the released order rows (they already carry `state_ref`) in one zstd file next to the `czst` chunks and fetching each snapshot by view and frame.

Two train matches, Team B's `join_match` run unmodified (commit `2fc34f4`), read times are the median of three:

| | `0826b26a` (798 orders) | `b2b2b16a` (6,938 orders) |
|---|---:|---:|
| Build, state embedded per order | 1.6 s | 5.3 s |
| Build, chunks and orders | 5.2 s | 8.5 s |
| Size, state embedded per order | 0.8 MiB | 23.7 MiB |
| Size, chunks and orders | 2.5 MiB | 6.2 MiB |
| Read every order with its state, embedded | 0.091 s | 1.79 s |
| Read every order with its state, chunks | 0.022 s | 0.074 s |

Both paths give the same state and action for all 7,736 orders. Reading is 4 to 24 times faster because each snapshot is fetched once as arrays and about half the orders share a snapshot with the previous order. Building is slower because every frame is converted, not only frames with an order. The chunks also keep the frames before each order, which the embedded file does not hold.

Team B's feature encoding and cache (about 27 minutes for 20 matches in their write-up) were not run, and nothing here was measured inside their training loop. Results are in `evidence/data-07/sample-v1/join-trial.json`.

```bash
git show origin/team-b/consolidated:scripts/data05_join.py > /tmp/data05_join.py
python3 scripts/data07_join_trial.py --restored runtime/data07/restored --teamb-join /tmp/data05_join.py \
    --work runtime/data07/join-trial --match 0826b26a1a437409a7511c93f6d6e253 --match b2b2b16ae0eaaba8b65de4a93a044d40
```

## Trial: OpenZL inside the chunks

[OpenZL](https://facebook.github.io/openzl) is a format-aware compressor that is told the type of each input. `scripts/data07_openzl_trial.py` rewrites the five `czst` shards with the same 128-frame chunks and index, compressing each chunk with OpenZL 0.3.0. A chunk is passed as eight typed numeric inputs, one per column group, and each goes to a brute-force selector over several typed graphs (generic, FieldLZ, zstd, byte transposition, float deconstruction, delta, tokenize, range pack). Every chunk decodes to the same arrays as the `czst` shard.

| Compressor in each chunk | Chunk data, MiB | Sequential, snapshots/s | Random 32-frame windows/s |
|---|---:|---:|---:|
| zstd level 3 (`czst`) | 16.1 | baseline in each row | baseline in each row |
| OpenZL | 13.3 (18% smaller) | 1,041,528 against 1,367,081 (24% slower) | 6,624 against 8,641 (23% slower) |
| OpenZL, level 9 | 12.8 (21% smaller) | 955,446 against 1,361,360 (30% slower) | 6,175 against 8,542 (28% slower) |
| OpenZL, checksums off | 13.3 (18% smaller) | 1,194,656 against 1,386,595 (14% slower) | 7,408 against 8,707 (15% slower) |

Each row was measured in its own run next to zstd on the same machine, median of three. These are raw chunk reads through `block`, without batch collation, so they are not comparable with the tables above.

OpenZL verifies checksums on read by default and the `czst` shards carry none, which accounts for about half of the read gap. The rest is the cost of decoding eight typed streams per chunk where zstd decodes one. zstd level 3 stays the choice for the training copy because read speed matters more than the 2.8 MiB saved. OpenZL's trained compressors are not exposed in the Python package and were not tried. Results are in `evidence/data-07/sample-v1/openzl-trial.json`.

```bash
python3 -m venv --system-site-packages runtime/data07/openzl-venv
runtime/data07/openzl-venv/bin/python -m pip install --no-deps openzl==0.3.0
runtime/data07/openzl-venv/bin/python scripts/data07_openzl_trial.py --derived runtime/data07/derived \
    --work runtime/data07/openzl/default --match <replay_id> [--level 9] [--no-checksums]
```

## One baseline run and one optimized run

`scripts/data07_compare.py` is the short version of the benchmark: it reads every snapshot of the five sample matches from the published capture stream (baseline) and from the zstd chunks (optimized), after checking that every snapshot rebuilt from the chunks is identical to the capture. Each read runs three times in a fresh process; the median is reported.

```bash
python3 scripts/restore_data05.py --release evidence/data-05/native-v1/release --out runtime/data07/restored
python3 scripts/data07_compare.py --restored runtime/data07/restored --derived runtime/data07/derived --out evidence/data-07/compare-v1
```

| Run | Snapshots read per second | Size on disk |
|---|---:|---:|
| Baseline, capture stream | 6,019 | 165.3 MB |
| Optimized, zstd chunks | 472,671 | 23.0 MB |

That is 79 times faster and 7.2 times smaller on 241,104 snapshots, all identical to the capture. The full benchmark above measured 82 times on the same machine; the difference is run-to-run variation. Results and the two figures are in `evidence/data-07/compare-v1/` (`results.json`, `read_speed.png`, `size.png`). The whole run takes under three minutes once the matches are restored.

## What is not done

- **Team B's training loop.** No end-to-end steps per second, time waiting for data, host-to-device transfer or GPU idle time was measured. The loader returns NumPy arrays and has not been connected to the B01 encoder.
- **Action targets.** The trial above stores order rows beside the chunks for two matches. The loader does not yet return DATA-04 action targets in a batch.
- **Player-safe observations.** The inputs are the `legacy-audit` captures. The frozen `data03-observation-v1` schema, with radar contacts and memory, is not covered.
- **Scale.** Five of twenty matches, one machine (Apple M2 Pro, 10 cores, 16 GiB), warm page cache only. Dropping the cache needs root on this host, so disk effects are reported as bytes read, not as time.
- **Downsampling.** No lossy or reduced-cadence derivative was built and no paired accuracy experiment was run.
- **Distributed sharding.** Worker sharding is tested by batch number on one machine. Multi-node sharding was not exercised.
- **Other candidates.** MosaicML Streaming was not tried.
- **Timing of the code revision.** The measurements were taken with an earlier revision of the benchmark script. Two later fixes do not change what is measured: a number type in the byte counter and resumable result files. `results.json` records the commit that holds the final script.

The DATA-07 issue stays open until the first three items are done.
