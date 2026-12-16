# DATA-06 experiment tracking export

The capture dashboard used by Team A runs on localhost. This static export links the recorded CPU extraction runs and their validation evidence.

| Run | Label | Records |
| --- | --- | --- |
| 1 worker | `baseline` | [Batch report](../../evidence/data-06/gcp-scaling.json) |
| 2 workers | `optimized` | [Batch report](../../evidence/data-06/gcp-scaling.json) |
| 4 workers | `optimized` | [Batch report](../../evidence/data-06/gcp-scaling.json) |

- [Scaling table](data06-scaling.md) and [throughput and memory figure](../figures/data06-scaling.png)
- [Fixed workload and resource caps](../../configs/data06-gcp-scaling.json), [per-match timings](../../evidence/data-06/gcp-scaling-match-timings.json), and [restart output comparison](../../evidence/data-06/gcp-restart.json)
- [Second-version pilot](../../evidence/data-06/gcp-pilot.json) and [bounded-join comparison](../../evidence/data-06/local-join-verification.json)
- [Matched DATA-03 adapter run records](../../evidence/data-03/adapter-performance-v1/measurements.json) and [capture benchmark documentation](../../docs/capture-native.md)

The logs cover CPU extraction throughput, memory, and output validation. The project-wide training dashboard and its GPU metrics and learning curves are pending.

From the repository root, regenerate the table and figure with `bash scripts/reproduce_submission.sh --figure results/figures/data06-scaling.png`. The PNG option uses the pinned Matplotlib in `environment.yml`.
