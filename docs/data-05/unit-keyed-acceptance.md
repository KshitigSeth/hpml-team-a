# DATA-05 unit-keyed acceptance

The native-v1 release remains immutable. Its original statistics pool unit fields across types. This supplement refits those fields by relationship and stable vocabulary ID using the match-scoped lookup from DATA-02.

## Reproduce

From the repository root, with Python 3.10 or newer and the complete native-v1 release checked out, run one match at a time. The script restores and checks only the state file for each training match. It checks the lookup, source hashes and recorded occurrence counts. It refuses to overwrite existing results. For a fresh reproduction, use a separate checkout without the generated unit-keyed-v1 directory.

```bash
python3 - <<'PY'
import csv, subprocess
with open('evidence/data-05/native-v1/validated_manifest.csv') as f:
    for row in csv.DictReader(f):
        if row['split'] == 'train':
            subprocess.run(['python3', 'scripts/refit_data05_unit_statistics.py',
                            '--match', row['replay_id']], check=True)
PY
python3 scripts/refit_data05_unit_statistics.py --aggregate
python3 scripts/audit_data05_unit_statistics.py
python3 -m unittest discover -s tests -p 'test_data05_unit_statistics.py' -q
```

If interrupted, run only missing training matches, then aggregate and audit. Each match is processed serially with a CPU time limit and a peak-memory check. Keep other capture jobs stopped.

## Contract

The key is `relation:stable_vocabulary_id`, with one-based IDs from the frozen vocabulary. The relation is `own` or `non_own_los`. Resolve the raw definition ID using the replay's table before looking up statistics. Unresolved IDs fail the fit. Own fields include position, health, maximum health, paralyze, capture, build progress and capped queue length. Non-own fields include position only. Missing values do not enter moments. Use the saved population scale, with scale 1 for constant or absent values, and preserve masks. Each eligible unit occurrence contributes once per human view before actual GameOver. These observations are correlated.

The supplement covers the legacy native observation fields. It does not certify the DATA-03 player-policy visibility contract. Validation and test matches do not contribute to fitted moments. The audit compares recombined unit moments to the published pooled fit and checks history bounds at lengths 1, 8, 32 and 128 with a 15-frame decision stride.

## Review

The original release and frozen 14/3/3 assignments remain unchanged. Review the generated acceptance audit and the source mapping with the training owner before closing issue #5. A harder map- or player-held-out split remains optional and would answer a different generalization question.

## Measured result

The refit completed on 14 training matches. The output contains 338 relationship and stable-ID keys. The audit reproduced all 12 pooled unit fields within floating-point tolerance, verified 20 release manifests and checked 174,046 history windows. The frozen split remains 14 train, 3 validation and 3 test. The complete repository test suite passed 193 tests.

See [the audit](../../evidence/data-05/unit-keyed-v1/acceptance-audit.json) and [the fitted statistics](../../evidence/data-05/unit-keyed-v1/training-statistics.json). The training owner still needs to review the corrected statistics before issue closure.
