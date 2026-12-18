# Recorded experiment dashboard

Historical export of committed measurements. Each row includes its experiment, label,
whether it is a recorded run, reused record, published aggregate, or audit, and
the original evidence path and selector. The collector does not create measurements.
The benchmark environments and commands are indexed in [configs/](../../configs/README.md).

- [Download or open the interactive HTML export](index.html)
- [Run records, CSV](runs.csv) · [JSON](runs.json)

## Matched before and after comparisons

| Experiment | Metric unit | Baseline | Optimized | Evidence |
| --- | --- | ---: | ---: | --- |
| JSON capture window | seconds | 77.24 | 31.34 | [Recorded result](../../evidence/capture-benchmark/v3/results.json) |
| Native capture window | seconds | 32.49 | 19.50 | [Recorded result](../../evidence/capture-native/v2/suite/results.json) |
| Observation adapter replay fixture | seconds | 5.24 | 4.35 | [Recorded result](../../evidence/data-03/adapter-performance-v1/measurements.json) |
| Million-row join peak RSS | MiB | 250.89 | 35.66 | [Recorded result](../../evidence/data-06/local-join-verification.json) |
| Eight-replay batch | minutes | 50.24 | 25.01 | [Recorded result](../../evidence/data-06/gcp-scaling.json) |
| Validated games per hour | games/h | 9.55 | 19.19 | [Recorded result](../../evidence/data-06/gcp-scaling.json) |
| Sequential reads (short DATA-07 comparison) | snapshots/s | 6,018.77 | 472,670.61 | [Recorded result](../../evidence/data-07/compare-v1/results.json) |
| Storage (short DATA-07 comparison) | MB | 165.34 | 23.00 | [Recorded result](../../evidence/data-07/compare-v1/results.json) |

## Experiment index

| Study | Exported records | Source files |
| --- | ---: | --- |
| DATA-01 baseline | 9 | [metrics.json](../../evidence/data-01/baseline/metrics.json) · [metrics.json](../../evidence/data-01/full-a/metrics.json) · [metrics.json](../../evidence/data-01/full-b/metrics.json) |
| Capture JSON v2 | 6 | [runs.json](../../evidence/capture-benchmark/v2/runs.json) |
| Capture JSON v3 | 6 | [runs.json](../../evidence/capture-benchmark/v3/runs.json) |
| Native opening v1 | 2 | [runs.json](../../evidence/capture-native/v1/opening/runs.json) · [interrupted.json](../../evidence/capture-native/v1/interrupted.json) |
| Native opening | 3 | [runs.json](../../evidence/capture-native/v2/opening/runs.json) |
| Native field deltas | 6 | [runs.json](../../evidence/capture-native/v2/suite/runs.json) |
| Capture JSON v1 | 1 | [failure.json](../../evidence/capture-benchmark/v1/failure.json) |
| DATA-03 controlled suite | 1 | [controlled_first_attempt.json](../../evidence/data-03/controlled_first_attempt.json) |
| DATA-02 inventory | 1 | [field_coverage.json](../../evidence/data-02/field_coverage.json) |
| DATA-03 adapter | 20 | [measurements.json](../../evidence/data-03/adapter-performance-v1/measurements.json) |
| DATA-04 timing | 3 | [full-a-summary.json](../../evidence/data-04/full-a-summary.json) |
| DATA-05 historical captures | 3 | [4693b26ab0bf32c982b0cb1598f8aaa6.run.json](../../evidence/data-05/completion/matches/4693b26ab0bf32c982b0cb1598f8aaa6.run.json) · [e28fb16a778090a7dc7fa6dbe4949483.run.json](../../evidence/data-05/completion/matches/e28fb16a778090a7dc7fa6dbe4949483.run.json) · [e2b6b16a5a79953532075f269ade4ab5.run.json](../../evidence/data-05/completion/matches/e2b6b16a5a79953532075f269ade4ab5.run.json) |
| DATA-05 native release | 20 | [0826b26a1a437409a7511c93f6d6e253.run.json](../../evidence/data-05/native-v1/matches/0826b26a1a437409a7511c93f6d6e253.run.json) · [0ceab16aac10ae50c5f1d7aebfb2c0ed.run.json](../../evidence/data-05/native-v1/matches/0ceab16aac10ae50c5f1d7aebfb2c0ed.run.json) · [1abab26ad021944255a890ffee3cfaf8.run.json](../../evidence/data-05/native-v1/matches/1abab26ad021944255a890ffee3cfaf8.run.json) · 17 further sources in the run table |
| DATA-05 acceptance | 1 | [acceptance-audit.json](../../evidence/data-05/unit-keyed-v1/acceptance-audit.json) |
| DATA-06 real join | 2 | [local-join-verification.json](../../evidence/data-06/local-join-verification.json) |
| DATA-06 join memory | 4 | [local-join-verification.json](../../evidence/data-06/local-join-verification.json) |
| DATA-06 GCP scaling | 3 | [gcp-scaling.json](../../evidence/data-06/gcp-scaling.json) |
| DATA-06 GCP scaling per replay | 24 | [gcp-scaling.json](../../evidence/data-06/gcp-scaling.json) |
| DATA-06 restart | 2 | [gcp-restart.json](../../evidence/data-06/gcp-restart.json) · [offline-restart-proof.json](../../evidence/data-06/offline-restart-proof.json) |
| DATA-06 submission reproduction | 4 | [join-memory-rerun.json](../../results/verification/join-memory-rerun.json) |
| DATA-08 pilot | 1 | [gcp-pilot.json](../../evidence/data-06/gcp-pilot.json) |
| DATA-07 conversion | 30 | [results.json](../../evidence/data-07/sample-v1/results.json) |
| DATA-07 sequential | 7 | [results.json](../../evidence/data-07/sample-v1/results.json) |
| DATA-07 random_windows | 34 | [results.json](../../evidence/data-07/sample-v1/results.json) |
| DATA-07 loader | 23 | [results.json](../../evidence/data-07/sample-v1/results.json) |
| DATA-07 sampler | 16 | [results.json](../../evidence/data-07/sample-v1/results.json) |
| DATA-07 short comparison | 2 | [results.json](../../evidence/data-07/compare-v1/results.json) |
| DATA-07 submission reproduction | 2 | [data07-rerun.json](../../results/verification/data07-rerun.json) |
| DATA-07 order reads | 4 | [join-trial.json](../../evidence/data-07/sample-v1/join-trial.json) |
| DATA-07 order-read reproduction | 4 | [data07-order-read-rerun.json](../../results/verification/data07-order-read-rerun.json) |
| DATA-07 OpenZL trial | 6 | [openzl-trial.json](../../evidence/data-07/sample-v1/openzl-trial.json) |
| DATA-08 production wave | 1 | [capture-report.json](../../evidence/data-08/raw-expansion-wave-001-v1/capture-report.json) |
| DATA-08 production wave per replay | 8 | [capture-report.json](../../evidence/data-08/raw-expansion-wave-001-v1/capture-report.json) |
| DATA-08 final corpus | 1 | [quality.json](../../evidence/data-08/raw-expansion-wave-001-v1/quality.json) |

## Scope

These are CPU-side replay, preprocessing and storage measurements.
Published aggregates summarize recorded repetitions. Full inputs, raw profiles, failure reports,
and validation records remain in [evidence/](../../evidence). The original 20-match release and
the final eight-capture expansion retain the legacy audit format. Training integration and
player-policy validation are remaining work, as described in the linked study documentation.

Regenerate: `bash scripts/reproduce_submission.sh`.
