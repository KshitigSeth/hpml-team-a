# HPML Final Project: Replay-to-Policy Learning in Beyond All Reason

> **Course:** COMS 6998 High Performance Machine Learning, Columbia University\
> **Semester:** Fall 2026\
> **Instructor:** Dr. Kaoutar El Maghraoui

## Team Information

- **Team ID:** Pending confirmation from the course signup sheet.
- **Team Name:** BAR replay-to-policy project.

This branch collects Team A’s data and extraction work. The [project plan](docs/project-plan.md) describes how data, training, inference, and evaluation fit together. The submission roster, UNIs, and GitHub handles are pending team confirmation.

### Contribution Statements

Each member supplies their own two-to-four-sentence statement before submission. Git history and the linked technical records identify the work on this branch. [Commit history](https://github.com/Na00s/hpml/commits/team-a/) · [Team A issue progress](docs/team-a-progress.md)

## Submission Links

| Item | Link |
| --- | --- |
| GitHub repository | [Na00s/hpml](https://github.com/Na00s/hpml) · [Team A branch](https://github.com/Na00s/hpml/tree/team-a) |
| Experiment-tracking dashboard (public) | [Team A static export](results/dashboard/README.md). Project-wide public URL pending. |
| Final report | [Pending in deliverables/](deliverables/README.md) |
| Final presentation | [Pending in deliverables/](deliverables/README.md) |

## 1. Problem Statement

How much history does a real-time Beyond All Reason (BAR) policy need, and what does that history cost in data processing, training, and inference? The data pipeline converts recorded games into earlier observations paired with the players’ requested actions. The experiments indexed here measure the CPU-side preparation workload for training, including replay execution, observation export, and bounded-memory causal joins.

## 2. Model and Setup

- **Model:** The Team A measurements cover replay extraction and preprocessing. The downstream imitation-policy model and training configuration are documented with Team B’s [20-match rerun](https://github.com/Na00s/hpml/blob/2fc34f43deaf4a12717fb0ed1ca50223b50d8d77/docs/data05/README.md).
- **Framework:** Recoil `2026.07.04` headless playback, custom Lua observation exporters, and Python replay decoding and joins. [Engine and asset pins](evidence/version-adapt/versions.json)
- **Dataset:** Public BAR human duels. The 20-match native release has 14 train, 3 validation, and 3 test matches. The separately published expansion checkpoint adds five validated second-version matches. The MIT license covers this repository’s original tools and documentation. See the upstream attribution for third-party data and assets. [Source archive](https://www.beyondallreason.info/replays) · [Native release](evidence/data-05/native-v1/README.md) · [Expansion index](evidence/data-08/raw-expansion-checkpoint-v1/index.json) · [Source attribution](NOTICE.md)
- **Changes from upstream:** Full-match capture and validation, native lossless state storage, frozen whole-match splits, player observation contract and stable unit-ID mapping, resumable extraction workers, and a disk-backed causal join. [Original prototype](PROTOTYPE_README.md) · [Capture transport](docs/capture-native.md) · [Observation contract](docs/data-03-observation-schema-v1.md) · [Worker and join implementation](docs/data-06.md)
- **Hardware:** The headline scaling run used one x86-64 Google Compute Engine N2 VM with 8 vCPUs, 32 GiB RAM, and a 100 GB balanced persistent disk. Each run used the same 6-vCPU quota, 24 GiB memory cap, and no swap. The bounded-join comparison ran separately on an arm64 Mac. [Scaling setup](docs/data-06.md#measured-on-google-compute-engine) · [Local join setup](evidence/data-06/local-join-verification.json)

## 3. Baseline, Bottleneck and Optimizations

- **Baseline:** One extraction worker on the frozen eight-replay workload. The separate join experiment uses the existing in-memory index as its baseline. [Scaling runs](results/dashboard/data06-scaling.md) · [Join baseline](evidence/data-06/local-join-verification.json)
- **Bottleneck:** Playback accounted for 2,832 of 3,014 serial batch seconds. The join experiment separately measured index memory as the number of state rows increased. [Playback profile](evidence/data-06/gcp-scaling-match-timings.json) · [Join measurements](evidence/data-06/local-join-verification.json)

| Hypothesis | Optimization | Predicted effect | Measured effect |
| --- | --- | --- | --- |
| See the [matched worker experiment](docs/data-06.md#fixed-workload-at-1-2-and-4-workers). | Use separate per-match work directories and compare 1, 2, and 4 workers on the same inputs. | Validated throughput under a fixed memory cap. | 9.55 → 19.19 games/hour from one to four workers. [Scaling table](results/dashboard/data06-scaling.md) |
| See the [join design and verification](docs/data-06.md#data-06-replay-extraction-and-scaling). | Move the join index to temporary SQLite with a 4 MiB page cache. | Bounded memory with equivalent causal joins. | Peak RSS fell from 250.89 to 35.66 MiB on the one-million-row test, with byte-equivalent output. [Join comparison](results/dashboard/README.md#data-06-experiment-tracking-export) |

## 4. Results Summary

| Metric | Baseline | Optimized | Change | Source (run or file) |
| --- | ---: | ---: | --- | --- |
| Validated games/hour | 9.55 | 19.19 | 2.01× | [Scaling table](results/dashboard/data06-scaling.md) |
| Validated player-hours/day | 78.07 | 156.84 | 2.01× | [Scaling table](results/dashboard/data06-scaling.md) |
| CPU-hours/game | 0.146 | 0.176 | 0.030 higher | [Scaling table](results/dashboard/data06-scaling.md) |
| Peak batch memory (GiB) | 5.76 | 19.02 | 13.26 higher | [Scaling table](results/dashboard/data06-scaling.md) |
| Peak join RSS on one million synthetic rows (MiB) | 250.89 | 35.66 | 85.8% lower | [Bounded-join comparison](results/dashboard/README.md#data-06-experiment-tracking-export) |

**Measurement method:** One fresh batch at each worker count, with the same eight replays, host, limits, requested playback speed, and verified asset-cache policy. Batch time covers extraction through validation. The separate macOS memory result uses one serial process per join mode per input size. [Benchmark method](docs/data-06.md#measured-on-google-compute-engine) · [Join measurement record](evidence/data-06/local-join-verification.json)

**Headline result:** On the fixed eight-replay benchmark, four workers validated **19.19 games/hour versus 9.55 with one worker**, with matching hashes for all 13 stable output files per replay. [Scaling table](results/dashboard/data06-scaling.md) · [Benchmark validation](evidence/data-06/gcp-scaling.json)

## 5. Repository Structure

```text
.
├── README.md
├── LICENSE
├── environment.yml        # pinned Python and figure dependency
├── configs/               # recorded workload and resource limits
├── scripts/               # extraction, validation, restoration, and reproduction
├── src/                   # submission table and figure generation
├── lua/                   # in-engine observation and audit exporters
├── schemas/               # versioned observation and command contracts
├── docs/                  # experiment protocols and project history
├── evidence/              # run logs, release indexes, and published artifacts
├── output/data-01/        # archived full-match deliverables and checksums
├── results/               # static experiment export and generated figure
├── deliverables/          # final report and presentation handoff
└── tests/                 # Python and Lua correctness checks
```

## 6. How to Reproduce

### 6.1 Environment

```bash
git clone --branch team-a https://github.com/Na00s/hpml.git
cd hpml
conda env create --file environment.yml
conda activate hpml-bar
```

The submission summary uses pinned Python 3.13.7 and the optional figure uses Matplotlib 3.10.8. Extraction uses Python’s standard library. Live replay runs require x86-64 Linux or WSL2, the pinned Recoil engine, GNU tools, and systemd with cgroup v2. The Python test suite also exercises the exporter when Lua and `luac` are installed. [Live-run setup](docs/data-06.md#linux-host-and-assets)

### 6.2 Data

```bash
python3 scripts/prepare_data06.py benchmark \
  --demos runtime/data06/demos --jobs output/person-3/benchmark.csv
python3 scripts/setup_data06_assets.py --jobs output/person-3/benchmark.csv
```

This prepares the pinned eight-replay workload and verifies the game and map assets. To inspect published captures directly, use the [DATA-01 full-match restore](output/data-01/README.md), [DATA-05 native release restore](evidence/data-05/native-v1/README.md), or [DATA-08 checkpoint restore](docs/data-06.md#data-08-corpus-expansion-handoff). The release indexes record archive parts and original file checksums. Restore expanded datasets under ignored `runtime/` or `output/` paths.

### 6.3 Baseline and Optimized Runs

Follow the [fixed-workload Linux benchmark](docs/data-06.md#fixed-workload-at-1-2-and-4-workers) from the repository root. It runs the one-worker baseline and the two- and four-worker configurations with identical inputs and resource caps. For the separate observation-adapter baseline and optimized code, follow the [matched adapter runs](docs/data-03-adapter-performance.md#reproduce).

### 6.4 Evaluation

```bash
python3 -m unittest discover -s tests -q
```

To compare fresh live runs, use the report command in the [scaling protocol](docs/data-06.md#fixed-workload-at-1-2-and-4-workers). It checks the workload, limits, and matching stable outputs before reporting speedup. The [restart protocol](docs/data-06.md#restart-proof) verifies checkpoint reuse and compares restored outputs with an uninterrupted run.

### 6.5 Profiling

The batch reports record stage wall times, CPU use, peak memory, and playback collection, encoding, and write times. Replay-level timings are in the [per-match profile](evidence/data-06/gcp-scaling-match-timings.json). For CPU call profiles of the observation adapter, follow the same input and variant setup in the [adapter report](docs/data-03-adapter-performance.md#reproduce) and append `--profile` in a separate pass.

### 6.6 Quickstart: Headline Result

Regenerate the table from the committed batch reports without downloading assets. Add the figure option to reproduce the PNG.

```bash
bash scripts/reproduce_submission.sh
bash scripts/reproduce_submission.sh --figure results/figures/data06-scaling.png
```

The quickstart reproduces the reported table and plot. Section 6.3 covers new engine timings. **Model checkpoints are unnecessary** for this CPU extraction experiment.

## 7. Experiment Tracking

- **Dashboard:** [Team A static export](results/dashboard/README.md) from the committed capture records.
- **Platform:** The capture dashboard runs on localhost. Its benchmark logs and CPU metrics are published as a static export under `results/dashboard/`. [Capture dashboard documentation](docs/data-05/dashboard.md)
- **Run tags:** The export labels the one-worker run `baseline` and the two- and four-worker runs `optimized`.
- **Report or saved view:** [Worker scaling table](results/dashboard/data06-scaling.md) · [Matched run and restart records](results/dashboard/README.md)

The project-wide public dashboard URL and training curves and GPU metrics remain pending for this submission.

## 8. Correctness, Trade-offs and Observations

**Correctness or quality check:** Each worker count validated the same eight matches. The batch comparison found byte-identical hashes for the 13 stable files per replay. The restart check separately compared a resumed and uninterrupted run on the same two matches. The disk-backed join was compared on complete legacy and native captures and on synthetic inputs. [Scaling validation](evidence/data-06/gcp-scaling.json) · [Restart validation](evidence/data-06/gcp-restart.json) · [Join equivalence](evidence/data-06/local-join-verification.json)

- **Bottleneck and long replay:** The recorded batch analysis identifies playback as the dominant stage and the SpeedMetal replay as the tail of the four-worker run. [Recorded scaling analysis](docs/data-06.md#measured-on-google-compute-engine)
- **Resource trade-off:** Four workers used 19.02 GiB peak memory, compared with 5.76 GiB for one worker. Parallel efficiency was 50.2%. [Scaling table](results/dashboard/data06-scaling.md)
- **Incompatible input:** Stronghold’s recorded clients broadcast conflicting game checksums. The expansion checkpoint retains the failure, and the revised manifest records split-matched replacements. [Checksum investigation](evidence/data-06/gcp-checksum-message-scope.json) · [Expansion handoff](docs/data-06.md#data-08-corpus-expansion-handoff)
- **Observation boundary:** The expansion checkpoint contains raw audit observations. The frozen player observation schema has separate producer and loader acceptance checks. [Checkpoint quality report](evidence/data-08/raw-expansion-checkpoint-v1/quality.json) · [Observation schema](docs/data-03-observation-schema-v1.md)

![Validated games per hour and peak memory for one, two, and four workers](results/figures/data06-scaling.png)

## 9. AI Use Disclosure

**Did your team use any AI tool in this project?**

- [ ] No, we did not use any AI tool.
- [x] Yes, as described below.

| Tool | What we used it for | Files or sections affected | How we checked the result |
| --- | --- | --- | --- |
| OpenAI Codex | David used it for implementation planning, code and test work, experiment-evidence checks, documentation and handoff drafts, branch integration, and submission formatting. | Team A observation tooling and documentation, the submission README, and the table and figure reproduction code. | Ran the merged test suite, checked the archive and run records, and regenerated the table and figure from the measured inputs. |

Team-wide review and additional member disclosures are pending. Include the reviewed disclosure in the final report appendix.

## 10. License and Citation

Original tools and documentation are released under the [MIT License](LICENSE). See [source attribution](NOTICE.md) for upstream material.

```bibtex
@misc{hpmlbar2026,
  title        = {Replay-to-Policy Learning in Beyond All Reason},
  year         = {2026},
  howpublished = {COMS 6998 Final Project, Columbia University},
  url          = {https://github.com/Na00s/hpml}
}
```

**Contact:** Open a [GitHub issue](https://github.com/Na00s/hpml/issues).
