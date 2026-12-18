# Submission reproduction checks

The [join-memory rerun](join-memory-rerun.json) is a fresh local reproduction of the
documented synthetic workload, created while preparing this repository for submission.
The source fixture row counts and file byte sizes match the historical evidence,
and the four emitted output hashes agree between the baseline and SQLite.
Published headline metrics use the original [recorded measurement](../../evidence/data-06/local-join-verification.json).

The standalone runnable harness is
[`scripts/benchmark_join_memory.py`](../../scripts/benchmark_join_memory.py).

## Submission checks

- Isolated environment: Python 3.13.5, NumPy 2.1.3, PyArrow 22.0.0,
  zstandard 0.23.0, Matplotlib 3.10.8 and Lua 5.4.8.
- Full regression command:
  `PYTHONPATH=scripts python3 -m unittest discover -s tests -q`
  passed 218 tests with no skips in the isolated environment.
- One published second-version pilot was freshly restored from the final
  DATA-08 expansion archive with 25 original file hashes verified.
- The synthetic memory harness reproduced exact output hashes at both
  documented state-row counts.
- The static dashboard renders all exported rows and the study, label and
  search controls were exercised in Chrome.
- The five-match DATA-07 short comparison was rerun in the pinned environment
  from restored release files. All 241,104 snapshots were reconstructed
  exactly. See the [fresh run record](data07-rerun.json). Its machine and
  measured times differ from the original DATA-07 report; the submission
  headline table retains the original matched results.
- The two-match order-read comparison ran using the exact archived Team B
  baseline file and the pinned environment. State equivalence was verified
  for all 7,736 order records. See the [fresh run record](data07-order-read-rerun.json).
