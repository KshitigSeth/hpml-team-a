# DATA-03 adapter performance

Two copy reductions preserve the candidate-0.2 record contract. The adapter hands newly assembled features to the builder without duplicating them first. The builder copies the top-level memory map and copies a contact's feature map when updating that contact. The builder still owns the validated output and memory copies. A rejected frame leaves prior memory intact.

The pinned 6,501-frame restricted replay trace contains 101,786 unit occurrences. In a separate CPU profile, cumulative time in `deepcopy` dropped from **8.93 s to 4.46 s**. Ordinary timed runs used one pinned CPU on the same Ryzen 7 7700X host, Python 3.13.7, identical warm input files, and five fresh-process trials per variant with alternating order. The pipeline decodes JSONL, adapts each frame, and serializes and hashes the result. Output disk writes and engine playback are outside the timed region. [Raw trial data](../evidence/data-03/adapter-performance-v1/measurements.json)

| Workload | Baseline wall median | Candidate wall median | Wall time reduction | Candidate adapter stage |
|---|---:|---:|---:|---:|
| Restricted replay, 6,501 frames | 5.240 s | 4.348 s | 17.0% | 2.651 s, down from 3.522 s |
| Active-player fixture, 1,111 frames | 0.251 s | 0.205 s | 18.3% | 0.117 s, down from 0.161 s |

Every trial produced the same canonical output byte count and SHA-256 for its workload. The controlled run includes LOS, radar, and aging memory, and the replay exercises more realistic unit and queue counts. Replay peak RSS was 21.6 MiB for both variants by median. CPU time fell alongside wall time, and decode plus serialization time moved little. The improvement comes from less CPU work copying nested data. No GPU or training throughput was measured. [Baseline profile](../evidence/data-03/adapter-performance-v1/baseline-replay.profile) · [Candidate profile](../evidence/data-03/adapter-performance-v1/candidate-replay.profile)

## Reproduce

Restore the exact input bytes from Git. The probe verifier checks perspective scope and frame continuity. The archive contains the API trace used in the benchmark.

```bash
sha256sum --check evidence/data-03/adapter-performance-v1/SHA256SUMS
run=$(mktemp -d /tmp/hpml-adapter-bench.XXXXXX)
gzip -dc evidence/data-03/adapter-performance-v1/restricted-replay.jsonl.gz > "$run/replay.jsonl"
python3 scripts/verify_controlled_bundle.py \
  evidence/data-03/observation-contract-v1/controlled-suite-results.tar.gz --out "$run/matched"
mkdir "$run/baseline" "$run/candidate"
candidate=$(git log -1 --format=%H -- evidence/data-03/adapter-performance-v1/measurements.json)
for name in restricted_view_adapter.py player_observation.py validate_visibility_probe.py; do
  git show "e84cd2f:scripts/$name" > "$run/baseline/$name"
  git show "$candidate:scripts/$name" > "$run/candidate/$name"
done
for variant in baseline candidate; do
  cp scripts/benchmark_observation_adapter.py "$run/$variant/"
  taskset -c 2 python3 "$run/$variant/benchmark_observation_adapter.py" \
    "$run/replay.jsonl" --allied-team 0 --repeats 5
  taskset -c 2 python3 "$run/$variant/benchmark_observation_adapter.py" \
    "$run/matched/player/data/data03_restricted_view.jsonl" --allied-team 0 --allied-team 2 --repeats 5
done
```

For matched timing trials, alternate which variant starts and run one repeat per process. Append `--profile` in separate passes to reproduce the cumulative call profiles. Choose the same available CPU for both variants if CPU 2 is unavailable.
