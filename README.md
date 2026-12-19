# BAR Data Pipeline at Scale

**Columbia University · COMS 6998 High Performance Machine Learning · Fall 2026**

Team 22 · Team A (Janati_1) · Instructor: Dr. Kaoutar El Maghraoui · Mentor: Ali Janati Idrissi

Team A develops the CPU-side data pipeline for learning policies from Beyond All Reason (BAR) human replays. The pipeline reconstructs observations, decodes original player-issued orders, builds causal state/action references, and validates and packages replay captures.

## Team information

| Member | UNI | GitHub | Technical work |
| --- | --- | --- | --- |
| Alan Kim | adk2183 | [@adk2183](https://github.com/adk2183) | Unit registries, storage formats, history sampler and training handoff ([representative commit](https://github.com/KshitigSeth/hpml-team-a/commit/8ecd1ae895cc59e73096d215c6b541517dbae074)) |
| David Tarrab | dt2811 | [@DavidTarrab](https://github.com/DavidTarrab) | Replay capture, field inventory, visibility contract and native capture encoding ([representative commit](https://github.com/KshitigSeth/hpml-team-a/commit/832ae2a76d5dadafe71553a9ea69bd090216028d)) |
| Young Kim | yk3057 | [@KimYoungMuri](https://github.com/KimYoungMuri) | Command/timing audit, stable unit-keyed statistics and frozen-split acceptance ([representative commit](https://github.com/KshitigSeth/hpml-team-a/commit/00332509d3922b4538e9056ec5ae8833c354a4c5)) |
| Kshitig Seth | ks4194 | [@KshitigSeth](https://github.com/KshitigSeth) | Bounded-memory joins, replay extraction and restart, VM scaling and corpus expansion ([representative commit](https://github.com/KshitigSeth/hpml-team-a/commit/69b45425ba73a9bcd3854b5ef391c71a4914e6a2)) |

### Contribution statements

**David Tarrab.** David established the full-match replay extraction baseline and profiled the state capture pipeline. He implemented and benchmarked JSON unit-delta and native binary field-delta encodings, optimized the observation adapter, and produced the validated 20-match release. He also conducted controlled visibility experiments and contributed to the frozen observation schema.

**Alan Kim.** Alan developed the replay census, deduplication process, frozen dataset splits, and cross-version unit ID registry. He implemented and benchmarked multiple storage formats, developed the zstd-chunked storage layout and deterministic history sampler, and verified data equivalence across storage representations.

**Young Kim.** Young developed the observation field inventory and streaming profiler, contributed to the restricted-view observation adapter, and conducted controlled visibility audits. He established the action timing contract, evaluated recipient coverage at different observation rates, and implemented and validated the training-only, unit-keyed statistics refit.

**Kshitig Seth.** Kshitig implemented the bounded-memory SQLite join and resumable replay extraction runner. He benchmarked parallel extraction at different worker counts on Google Cloud and verified output equivalence and restart correctness. He also validated second-version compatibility, produced eight additional raw replay captures, and documented corpus quality and capacity estimates.

## Submission links

| Item | Link |
| --- | --- |
| Submission repository | [KshitigSeth/hpml-team-a](https://github.com/KshitigSeth/hpml-team-a) |
| Original research repository | [Na00s/hpml, Team A branch](https://github.com/Na00s/hpml/tree/team-a) |
| Experiment tracking export | [Dashboard](results/dashboard/README.md) · [Interactive HTML](results/dashboard/index.html) · [Run CSV](results/dashboard/runs.csv) |
| Final report | [PDF](deliverables/Team22_HPML_Final_Report.pdf) |
| Final presentation | [PDF](deliverables/Team22_HPML_Final_Presentation.pdf) |

This submission repository preserves the original Team A commit history. The [historical project plan and prototype](archive/README.md) provide upstream context for the team's changes.

## 1. Problem statement

A real-time strategy replay records player orders and provides the inputs the game engine needs to reconstruct the match. Imitation learning requires structured observations and the corresponding requested actions. BAR adds changing unit populations, partial visibility, memory and variable order timings. The [original prototype](archive/PROTOTYPE_README.md) demonstrated paired extraction on a one-minute sample; Team A extended it to full-match capture, reproducible releases and a scalable storage and sampling pipeline.

The measured workload is **data preparation for training**, from replay simulation and serialization to state/action joins, storage and history-window loading. The main measured costs are capture computation and serialization, join memory, and storage/loader throughput. The dataset and contracts support downstream model training and inference.

## 2. Model and experimental setup

- **Game and replay engine:** Beyond All Reason, Recoil `2026.07.04` (Linux x86-64), with the two pinned BAR game versions `test-31368-8379d65` and `test-31479-433a460`. [Version and asset pins](evidence/version-adapt/versions.json)
- **Frameworks:** Python replay decoding, capture validation and batch processing; Lua capture widgets and native engine packing; SQLite for the bounded join; NumPy, Parquet/Arrow and zstd for the storage comparison. [Environment](environment.yml)
- **Data:** [BAR's replay archive](https://www.beyondallreason.info/replays). The [frozen native release](evidence/data-05/native-v1/README.md) comprises 20 whole human-duel matches (14 train, 3 validation, 3 test). The [raw expansion](evidence/data-08/raw-expansion-wave-001-v1/index.json) adds eight validated captures, for 28 total. The 20-match release contains legacy audit observations; the eight expansion captures use the same raw audit schema. [Dataset details and limits](docs/data-05/completion.md)
- **Timing:** raw observations at 30 Hz, original requested orders retained at their recorded frames, strict earlier-observation joins; audited 2/5/30 Hz grids. [Action contract](docs/data-04/action_contract.md)
- **Hardware:** capture and observation work on the recorded Ryzen 7 7700X host; worker scaling on a GCE N2 VM (8 vCPUs, 32 GiB, 100 GB balanced disk, batch cap 6 vCPUs/24 GiB, no swap); join memory testing on macOS arm64; loader reading on an Apple M2 Pro (10 logical CPUs, 16 GiB). Exact per-study parameters and evidence are in [configs/](configs/README.md).

## 3. Baselines, profiling and optimizations

The measured full replay established reproducibility and identified playback/export as the largest timed stage: 251.58 s versus 0.10 s decoding and 9.53 s joining on the initial full run. [DATA-01 baseline measurements](docs/data-01/results.md)

| Comparison | Optimization and measured scope | Detailed evidence |
| --- | --- | --- |
| Full JSON → compact JSON | Changed-unit records, shared within-frame queries, buffered writes and references; same 300-frame replay section | [Capture performance](docs/capture-performance.md) |
| Compact JSON → native field deltas | Native packing and changed-field records; separate repeated 300-frame suite | [Native capture](docs/capture-native.md) |
| Player observation adapter | Reduce copying while preserving player-scoped output | [Adapter profiling](docs/data-03-adapter-performance.md) |
| Observation timing | Compare 30, 5 and 2 Hz eligibility, ages and recipient coverage | [Action audit](docs/data-04/audit.md) |
| Dataset acceptance | Frozen whole-match splits, train-only unit-keyed streaming statistics, history-boundary checks | [Acceptance audit](docs/data-05/unit-keyed-acceptance.md) |
| Causal join | Disk-backed SQLite index with 4 MiB page cache; identical outputs | [DATA-06 memory and restart](docs/data-06.md) |
| Replay execution | Isolated, restartable worker slots for independent matched replays | [DATA-06 scaling](docs/data-06.md#fixed-workload-at-1-2-and-4-workers) |
| Training storage and sampler | Chunked zstd storage, slice reads and seeded whole-match history schedules | [DATA-07 experiments](docs/data-07.md) |

## 4. Results summary

| Metric | Baseline | Optimized | Change | Source |
| --- | ---: | ---: | ---: | --- |
| 300-frame JSON capture window | 77.24 s | 31.34 s | 2.46× faster | [Matched profiles](evidence/capture-benchmark/v3/results.json) |
| Raw JSON state bytes | 528.49 MB | 69.28 MB | 86.9% smaller | [Exact archived sizes](evidence/capture-benchmark/v3/measured-summary.json) |
| Separate native capture window | 32.49 s | 19.50 s | 40.0% less time | [Matched native profiles](evidence/capture-native/v2/suite/results.json) |
| Raw native state bytes | 69.28 MB | 4.28 MB | 93.8% smaller | [Exact native sizes](evidence/capture-native/v2/suite/results.json) |
| Observation adapter replay fixture | 5.24 s | 4.35 s | 17.0% less time | [Matched adapter trials](evidence/data-03/adapter-performance-v1/measurements.json) |
| Peak join memory, 1M synthetic rows | 250.89 MiB | 35.66 MiB | 85.8% lower | [Offline join evidence](evidence/data-06/local-join-verification.json) |
| Batch wall time, 8 fixed replays | 50.2 min | 25.0 min | 2.01× faster | [1/2/4 worker reports](evidence/data-06/gcp-scaling.json) |
| Validated replays per hour | 9.55 | 19.19 | 2.01× higher | [GCP scaling](evidence/data-06/gcp-scaling.json) |
| Peak batch memory | 5.76 GiB | 19.02 GiB | +13.26 GiB | [GCP scaling](evidence/data-06/gcp-scaling.json) |
| Sequential snapshots/s, full DATA-07 storage study | 5,879 | 480,949 | 82× higher | [Full five-match study](evidence/data-07/sample-v1/results.json) |
| Sequential snapshots/s, short DATA-07 comparison | 6,019 | 472,671 | 79× higher | [Five-match results](evidence/data-07/compare-v1/results.json) |
| Five-match data size, same short comparison | 165.3 MB | 23.0 MB | 7.2× smaller | [Five-match results](evidence/data-07/compare-v1/results.json) |

The two 300-frame capture suites are separate matched comparisons, with two repetitions per mode. The worker experiment uses single runs at each of 1, 2 and 4 workers, with the same inputs, asset-cache policy and resource caps. The separate DATA-07 short comparison reports three-repetition medians with a warm page cache and reconstruction checks. See the [recorded experiment dashboard](results/dashboard/README.md) for additional configurations, ablations and run-level data.

![Worker scaling and peak batch memory](results/figures/data06-worker-scaling.png)

![Sequential read throughput on five identical matches](results/figures/data07-read-speed.png)

The final corpus includes **28 validated matches**, 20 from the frozen native release and eight new raw captures. The production wave validated 7/8 attempted matches in about 150 minutes; it reached 2.79 validated matches/hour. The replay with conflicting historical content checksums was excluded. We record the 972-match shortfall against the 1,000-match target and the duration-based capacity forecast as a projection. [Expansion quality report](evidence/data-08/raw-expansion-wave-001-v1/quality.json) · [Capacity plan](evidence/data-08/raw-expansion-wave-001-v1/capacity-plan.json)

## 5. Repository structure

```text
.
├── README.md
├── LICENSE
├── NOTICE.md
├── environment.yml
├── configs/          # per-experiment configuration and evidence index
├── scripts/          # extraction, profiling, verification and reproduction
├── src/              # submission result collector and static dashboard template
├── lua/              # engine capture widgets and audit helpers
├── schemas/          # versioned observation and action contracts
├── tests/            # regression and correctness checks
├── examples/         # small replay-derived and synthetic fixtures
├── docs/             # original measurement methods, runbooks and findings
├── evidence/         # historical run records, published archives and checksums
├── output/           # original versioned archived release files
├── results/          # submission dashboard and selected figures
├── deliverables/     # final presentation and submission documents
├── archive/         # original project and prototype documentation
└── web/             # historical local capture-progress monitor
```

## 6. How to reproduce

### 6.1 Environment

```bash
git clone https://github.com/KshitigSeth/hpml-team-a.git
cd hpml-team-a
conda env create -f environment.yml
conda activate hpml-bar
```

Live replay runs need x86-64 Linux/WSL2, GNU timing/coreutils and systemd with cgroup v2. Many offline audits and extraction utilities use Python's standard library. The environment records the measured DATA-07 dependency versions with pinned plotting and standalone Lua test dependencies. Other experiment environments and their measured settings are retained separately. See [reproduction and environment notes](docs/submission-reproduction.md).

### 6.2 Quickstart

Regenerate the recorded-run export and matched result table (no engine or GPU required):

```bash
bash scripts/reproduce_submission.sh
PYTHONPATH=scripts python3 -m unittest discover -s tests -p 'test_data06.py' -v
PYTHONPATH=scripts python3 -m unittest discover -s tests -p 'test_join.py' -v
```

Restore and checksum-verify the final eight raw captures:

```bash
python3 scripts/restore_data05.py \
  --release evidence/data-08/raw-expansion-wave-001-v1 \
  --out runtime/submission-expansion-restored
```

The [restoration guide](docs/submission-reproduction.md) also covers the original release and smaller example. Cached replay/game assets are prepared from pinned downloads; upstream licenses and attribution are in [NOTICE.md](NOTICE.md).

### 6.3 Baseline and optimized measurements

Rerun the synthetic memory comparison:

```bash
python3 scripts/benchmark_join_memory.py --out runtime/submission/join-memory.json
```

Rerun the five-match storage comparison, which verifies all reconstructed snapshots:

```bash
for match in b2b2b16ae0eaaba8b65de4a93a044d40 e680b26a14e52b68c49dcb3a3abce6e8 \
  0826b26a1a437409a7511c93f6d6e253 beb5b16aa654fd087da54b7ebcb973f7 \
  326cb16ab00eda55152b7a10a7e5433b; do
  python3 scripts/restore_data05.py --release evidence/data-05/native-v1/release \
    --match "$match" --out runtime/submission/data07/restored
done
python3 scripts/data07_compare.py --restored runtime/submission/data07/restored \
  --derived runtime/submission/data07/derived --out runtime/submission/data07/compare
```

For the live capture and parallel extraction experiments, see the [capture benchmarks](docs/submission-reproduction.md#4-capture-and-observation-benchmarks) and [GCP scaling protocol](docs/submission-reproduction.md#5-data-06-join-memory-and-extraction-benchmark).

## 7. Experiment tracking

The [static dashboard](results/dashboard/README.md) is generated directly from published run records. It contains baseline, optimized, ablation, pilot, production and audit labels, source file paths and configuration details. Download the [CSV](results/dashboard/runs.csv) or [JSON](results/dashboard/runs.json) for further analysis. The original profiles, failed attempts and per-trial details are retained under [evidence/](evidence). The Team A workload uses CPU-side replay/preprocessing metrics, including wall time, peak memory, throughput, output bytes and correctness; downstream model training curves and GPU measurements are part of the training and inference studies.

## 8. Correctness, trade-offs and limitations

- The capture comparisons require exact canonical decoded observations, complete section frame coverage across perspectives and unchanged order references. [Capture validation](docs/capture-native.md)
- The observation contract preserves availability and provenance, including radar-only positions and timestamped last-known data. Controlled checks and fixtures are published; regular v1 capture-to-loader integration remains to be validated. [Observation handoff](docs/data-03-team-b-v1-handoff.md)
- The full action audit joined the 2,802 decoded request records at all three tested rates; missing recipient occurrences increased at lower observation rates. [Timing and recipient audit](evidence/data-04/full-a-summary.json)
- Whole-match splits remain fixed and train-only moments are fitted on 14 matches. The unit-keyed refit checked 338 keys and 174,046 history windows. [Acceptance](evidence/data-05/unit-keyed-v1/acceptance-audit.json)
- In the matched worker comparison, all eight replays passed at each worker count. Thirteen stable files per replay matched across runs. The interrupted/restarted experiment reproduced completed outputs. [Scaling](evidence/data-06/gcp-scaling.json) · [Restart proof](evidence/data-06/gcp-restart.json)
- DATA-07 compares identical data and checks reconstructed snapshots and batch hashes. It measures warm-cache reads and loading on five matches. End-to-end throughput within Team B's training loop and the v1 input transform remain further work. [Storage report](docs/data-07.md)

## 9. AI use disclosure
**Did your team use any AI tool in this project?**

- [ ] No, we did not use any AI tool.
- [x] Yes, as described below.

In accordance with the instructions provided by our mentor, Ali Janati, at the beginning of the project (written via email), our team used AI coding assistants, including OpenAI Codex and Claude Code, to support code debugging, testing, and script refactoring. AI assistance was also used for GitHub repository management, experiment tracking, and organizing results. We verified any generated code through testing, reproducibility checks, and comparisons against the original experimental evidence.
AI was not used for parts that require critical thinking and evaluation, such as analyzing results, devising optimizations, writing reports or creating presentation materials.

By submitting, the team confirms that the analysis, interpretations, and conclusions are our own and that all AI assistance is disclosed above.

## 10. License and citation

The original tools and documentation are released under the [MIT License](LICENSE). See [NOTICE.md](NOTICE.md) for upstream source attribution, replay-data provenance and the distinction between the original software license and third-party materials.

```bibtex
@misc{seth2026bardata,
  title = {BAR Data Pipeline at Scale},
  author = {Seth, Kshitig and Kim, Alan and Tarrab, David and Kim, Young},
  year = {2026},
  note = {HPML Fall 2026 Final Project, Columbia University, Team A (Janati_1)},
  url = {https://github.com/KshitigSeth/hpml-team-a}
}
```
