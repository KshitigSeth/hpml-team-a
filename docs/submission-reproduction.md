# Submission reproduction guide

Commands run from the repository root. The submission export reads the historical
measurements and the following commands rerun or verify the underlying experiments.
The original evidence retains code commits, inputs, run configurations and
measurements. Write new results to `runtime/` or another fresh, ignored output directory.

## 1. Recorded result export and basic correctness

```bash
./scripts/reproduce_submission.sh
PYTHONPATH=scripts python3 -m unittest discover -s tests -p 'test_join.py' -v
PYTHONPATH=scripts python3 -m unittest discover -s tests -p 'test_data06.py' -v
```

The dashboard requires Python's standard library. Open
`results/dashboard/index.html` locally to browse and filter the records. The
generated export is versioned under `results/dashboard/`.

## 2. Environment and assets

Use `environment.yml` for the recorded DATA-07 package versions (Python 3.13.5,
NumPy 2.1.3, PyArrow 22.0.0 and zstandard 0.23.0). See
[DATA-07 environment record](../evidence/data-07/compare-v1/results.json).
Matplotlib is pinned for figure regeneration and standalone Lua for the exporter regression tests. The optional OpenZL comparison
uses OpenZL 0.3.0 as specified in the [study](data-07.md#trial-openzl-inside-the-chunks).

Full engine runs use x86-64 Linux or WSL2, Recoil 2026.07.04,
the exact BAR game and map archives documented in
[version pins](../evidence/version-adapt/versions.json), GNU time/coreutils,
7-Zip, and systemd with cgroup v2. Follow the pinned
[engine/asset download and hash verification](data-01/reproduce.md).
The published unit registry files are used by the extraction runner.
Regenerating the registry itself requires Lupa (see [unit version adaptation](version-adapt.md)).
The saved run manifests and run reports record each measurement environment.

## 3. Restore and verify published captures

Run in a fresh destination. The restorer checks every compressed part, every
decompressed part, and the original file SHA-256 and length.
To verify the second-version pilot only:

```bash
python3 scripts/restore_data05.py \
  --release evidence/data-08/raw-expansion-pilot-v1 \
  --out runtime/submission/pilot
```

To restore the 20-match release and then the final eight raw expansions
(the restored files total several GB):

```bash
python3 scripts/restore_data05.py \
  --release evidence/data-05/native-v1/release \
  --out runtime/submission/data05
python3 scripts/restore_data05.py \
  --release evidence/data-08/raw-expansion-wave-001-v1 \
  --out runtime/submission/data08
```

- [DATA-01 full match](data-01/reproduce.md)
- [DATA-05 independent restore and validation](../evidence/data-05/native-v1/README.md)
- [DATA-08 capacity and quality evidence](../evidence/data-08/raw-expansion-wave-001-v1/index.json)

## 4. Capture and observation benchmarks

| Study | Reproduction and validation |
| --- | --- |
| Full-match DATA-01 baseline | [Replay baseline, full playback and repeated validation](data-01/reproduce.md) |
| Legacy vs compact JSON | [300-frame benchmark protocol, fresh run and hash checks](capture-performance.md#benchmark-protocol) |
| Native packing and field deltas | [Fresh matched section runs and independent canonical-equality checks](capture-native.md#read-restore-and-verify) |
| DATA-02 field coverage | [Field inventory and profiling guide](data-02-field-inventory.md) |
| DATA-03 visibility and adapter | [Controlled suite](data-03-controlled-suite.md) · [matched adapter benchmark commands](data-03-adapter-performance.md) |
| DATA-04 timing and packet order | [Action audit and fixture commands](data-04/audit.md) |
| DATA-05 train-only statistics | [Refit script, checks and acceptance](data-05/unit-keyed-acceptance.md) |

The DATA-01 capture, controlled studies and native/JSON benchmark archives contain
the original measured files. Asset setup and the resource control described in
the corresponding study are required for matched live measurements. RAW state
observations are recorded at 30 Hz; eligibility and sampling are downstream.

## 5. DATA-06 join memory and extraction benchmark

The original [join comparison](../evidence/data-06/local-join-verification.json)
records the in-memory baseline commit and the disk-index measurements.
The synthetic harness rebuilds the documented two-view, empty-unit-list fixture
with 100,000 and 1,000,000 state rows and the recorded state byte sizes. It runs
both versions in fresh child processes and compares the four joined output files.
It writes fresh local measurements, so timings and RSS depend on the host.

```bash
python3 scripts/benchmark_join_memory.py \
  --out runtime/submission/join-memory.json
```

To rerun the matched eight-replay worker experiment, use the pinned assets
on a dedicated Linux x86-64 VM with the recorded 8-vCPU/32-GiB configuration.
The following is the same resource-capped command sequence documented in
[DATA-06](data-06.md#fixed-workload-at-1-2-and-4-workers).

```bash
python3 scripts/prepare_data06.py benchmark \
  --demos runtime/data06/demos --jobs output/person-3/benchmark.csv
python3 scripts/setup_data06_assets.py --jobs output/person-3/benchmark.csv

for workers in 1 2 4; do
  systemd-run --user --wait --collect --pipe --unit="hpml-submission-bench-$workers" \
    -p WorkingDirectory="$PWD" -p MemoryMax=24G -p MemorySwapMax=0 \
    -p CPUQuota=600% -p Nice=10 -p IOSchedulingClass=idle \
    -p OOMScoreAdjust=500 -p OOMPolicy=stop \
    python3 scripts/run_data06.py --workers "$workers" \
    --jobs output/person-3/benchmark.csv --out "runtime/submission/bench-$workers"
done

python3 scripts/report_data06.py benchmark \
  runtime/submission/bench-{1,2,4}/batch-report.json \
  --out runtime/submission/scaling.json
```

See [the restart experiment](data-06.md#restart-proof) for the intentional
interruption/resume procedure and offline restart verifier.
The same runner, pinned candidate manifests and [final wave evidence](data-06.md#data-08-corpus-expansion-handoff)
document corpus production.

## 6. DATA-07 short matched storage benchmark

The short comparison reconstructs five identical released matches,
verifies snapshot parity, then measures the baseline and chunked layout.
The published result and the full benchmark are documented in
[DATA-07](data-07.md#one-baseline-run-and-one-optimized-run).
Use the pinned DATA-07 environment above.

```bash
for match in b2b2b16ae0eaaba8b65de4a93a044d40 e680b26a14e52b68c49dcb3a3abce6e8 \
  0826b26a1a437409a7511c93f6d6e253 beb5b16aa654fd087da54b7ebcb973f7 \
  326cb16ab00eda55152b7a10a7e5433b; do
  python3 scripts/restore_data05.py --release evidence/data-05/native-v1/release \
    --match "$match" --out runtime/submission/data07/restored
done
python3 scripts/data07_compare.py --restored runtime/submission/data07/restored \
  --derived runtime/submission/data07/derived --out runtime/submission/data07/compare
PYTHONPATH=scripts python3 -m unittest discover -s tests -p 'test_data07.py'
```

The original [full format, sampler and worker comparisons](data-07.md) specify
the other configurations and their command lines. The order-read trial uses the original Team B join code pinned at commit
`2fc34f4`. Its [unaltered baseline file](../archive/upstream/data05_join.py)
is included with attribution, so the standalone submission can reproduce the
two-match trial using the restored DATA-07 sample:

```bash
python3 scripts/data07_join_trial.py --restored runtime/submission/data07/restored \
  --teamb-join archive/upstream/data05_join.py --work runtime/submission/data07/join-trial \
  --match 0826b26a1a437409a7511c93f6d6e253 --match b2b2b16ae0eaaba8b65de4a93a044d40
```
