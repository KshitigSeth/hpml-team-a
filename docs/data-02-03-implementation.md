# DATA-02 and DATA-03 implementation checkpoint

## DATA-02 baseline and production experiment

The pinned DATA-01 export reproduced **43,274 preterminal human rows, 2,293,195 unit occurrences, and 47 gameplay excerpts**. The scene report matched exactly. The field report matched after removing the input path and elapsed time. The baseline scan took **52.66 s wall time and 18 MiB peak RSS** on a Ryzen 7 7700X under WSL2. This is a single baseline measurement with an uncontrolled disk cache. The performance experiment still needs a stage profile and a same-workload comparison against an equivalent candidate. [Reproduction measurements](../evidence/data-02/observation-contract-v1/baseline-reproduction.json) · [Baseline commands](data-02-03-completion-plan.md#1-reproduce-the-baseline)

The artificial active-player factory run matched synchronized audit samples at all seven checkpoints. Build progress increased from `0.144279` to `0.218905` while active, then stayed at `0.343284` across 30 frames with the factory stunned and three build commands still queued. The generic command queue was empty in every state. The active-player factory queue and count APIs exposed these differences. [Raw production bundle](../evidence/data-02/observation-contract-v1/production-fixture.tar.gz) · [Validation](../evidence/data-02/observation-contract-v1/production-validation.json) · [Pinned Recoil read APIs](https://github.com/beyond-all-reason/RecoilEngine/blob/2026.07.04/rts/Lua/LuaSyncedRead.cpp)

| Condition | Generic queue length | Factory queue length at cap 16 | Factory command count |
|---|---:|---:|---:|
| Idle | 0 | 0 | 0 |
| Active | 0 | 3 | 3 |
| Blocked by paralysis | 0 | 3 | 3 |
| Blocked, exactly at cap | 0 | 16 | 16 |
| Blocked, above cap | 0 | 16 | 20 |

Use `GetFactoryCommands` for the production queue and `GetFactoryCommandCount` to distinguish exactly full occupancy from proven truncation on an own factory. Preserve queue order and treat a missing count as unknown. `GetUnitIsBuilding`, `GetUnitIsBeingBuilt`, and the stunned flag are candidate inputs for distinguishing active and blocked production. The run used one own `armlab` in the pinned game. Broader factory and relation coverage, resource accounting cadence, UI review and field approval remain open. The optional probe records evidence outside the policy export.

Restore and verify the production run with Python 3.12+ from the repository root. Use a fresh directory.

```bash
sha256sum --check evidence/data-02/observation-contract-v1/SHA256SUMS
production_dir=$(mktemp -d /tmp/hpml-production.XXXXXX)
tar -xzf evidence/data-02/observation-contract-v1/production-fixture.tar.gz -C "$production_dir"
python3 scripts/validate_production_fixture.py "$production_dir/data/infolog.txt"
```

To reproduce the engine run, use the pinned assets, seed, and a fresh destination. The production validator checks the separate factory experiment in `infolog.txt`.

```bash
python3 scripts/run_controlled_visibility.py --engine runtime/engine --assets runtime/data \
  --out output/data-02/production-reproduction --perspective active_player \
  --production-fixture --seed 1701 --timeout 180
python3 scripts/validate_production_fixture.py output/data-02/production-reproduction/data/infolog.txt
```

## DATA-03 matched capture

The fresh matched suite reproduced **22 of 22 checkpoints** and **1,111 matching frames** under the original startup control. Both probe streams have the exact SHA-256 values recorded for the earlier matched-startup run. The new archive holds the complete indexed files from both runs, and the verifier independently reruns the scenario validators, API comparison, and queue diagnostics. Schema approval still requires the player-facing UI review, explicit policy choices, and a passing check through the production normalizer and history loader. [Complete suite archive](../evidence/data-03/observation-contract-v1/controlled-suite-results.tar.gz) · [Verification](../evidence/data-03/observation-contract-v1/verification.json)

```bash
sha256sum --check evidence/data-03/observation-contract-v1/SHA256SUMS
mkdir -p output/data-03
python3 scripts/verify_controlled_bundle.py \
  evidence/data-03/observation-contract-v1/controlled-suite-results.tar.gz \
  --out output/data-03/observation-contract-matched-v1-restored
```

## Match-scoped unit IDs

The [match lookup](../evidence/data-02/observation-contract-v1/match-unit-tables-v1.json) restores and hash-checks source demos from the published native release, applies the audited game loading rules to each lobby's settings, and fingerprints each unique lookup. It preserves the frozen 14/3/3 split and identifies two tables across the 20 matches. Seventeen matches use the 587-unit table and three use the 940-unit extra-units table.

Resolve the replay ID to `matches[replay_id].table_sha256` and use that key in `tables`. A raw engine ID `N` uses index `N - 1` in `unit_names` and `vocabulary_ids`; the stable vocabulary ID itself is one-based. Resolve negative build commands and queued negative build IDs through the same lookup using their absolute ID. Preserve raw IDs for audit and apply the lookup only after checking visibility. An unresolved ID or a match marked `engine_table_required` needs an explicit unresolved outcome. [Registry and second-version scope](version-adapt.md)

For example, raw ID 344 maps to `corexp` in the standard table and `corcom` in the extra-units table. The standard-table `corcom` is raw ID 303. Both `corcom` records map to the same stable vocabulary ID. Person 4 can use the lookup for a separately versioned, train-only refit of unit-keyed statistics.

The read-only unit-table widget ran on one pinned replay per table. The prediction matched all **587** engine entries for `326cb16a…` and all **940** for `f4e1b16a…`. The test suite compares the full saved dictionaries against the generated lookup. Future engine-table checks can enable `BAR Unit Table Export` alongside the state widget in an isolated replay directory prepared by `scripts/prepare_runtime.py`. The exporter writes `bar_unit_table.json` at initialization. Pass it with the matching replay to `unit_registry.py check-export`. Second-version playback is a separate acceptance step. [Standard engine table](../evidence/data-02/observation-contract-v1/engine-unit-table-326cb16ab00eda55152b7a10a7e5433b.json) · [Extra-units engine table](../evidence/data-02/observation-contract-v1/engine-unit-table-f4e1b16a2896f1b927a228e3fefdefd3.json)

```bash
python3 scripts/build_match_unit_tables.py --out output/data-02/match-unit-tables-reproduced.json
cmp output/data-02/match-unit-tables-reproduced.json \
  evidence/data-02/observation-contract-v1/match-unit-tables-v1.json
```
