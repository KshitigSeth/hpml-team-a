# DATA-05 completion and reproduction

The [acceptance plan](completion-plan.md) follows [issue #5](https://github.com/Na00s/hpml/issues/5). The frozen first 20 and their 14 train / 3 validation / 3 test assignments are unchanged. Full release acceptance is pending until all 20 match manifests, `release/index.json`, the aggregate evidence and a fresh GitHub retrieval audit are published. An individual match checkpoint contains its complete files, rather than excerpts.

## Evidence and loading

The November 12 [census report](README.md) describes the 361 eligible downloads and deterministic selection. [Input provenance](../../evidence/data-05/completion/input-provenance.json) records hashes of all frozen inputs. Later processing results live under `evidence/data-05/completion/`; they do not replace the frozen census or its estimated frame counts.

The production filtering/splitting/selection command was rerun on the frozen inputs. Both the 361-match split CSV and the first-20 CSV reproduced byte for byte; see [the measured check](../../evidence/data-05/completion/frozen-split-reproduction.json). This proves the recorded selection without changing any assignment. Actual captured history boundaries have a separate final audit.

Restore an individually published match using the [release instructions](../../output/data-05/release/README.md). Once the full index is published, restore all matches with:

```bash
python3 scripts/restore_data05.py
```

Each restored match contains the exact 30 Hz state JSONL, original requested commands/packets, F-1 pairs, ordered action groups, outcomes and validation/provenance records. Restoration checks compressed parts, decompressed parts and complete original file SHA-256 values and sizes. It refuses to overwrite different existing files. The public source demo is preserved byte for byte. Original identifying startscripts and engine logs remain outside routine reports.

Use the final `evidence/data-05/completion/validated_manifest.csv` for loading: it records actual engine GameOver frames, source hashes and frozen splits. The older split CSV's `frames` values are archive-duration estimates. Exclude observations at or after actual GameOver from model input. Both player views share the same replay ID/split. A history uses only consecutive frames within that match's preterminal interval; never concatenate matches and then slice histories across the join. The saved history audit uses lengths 1, 8, 32 and 128 at decision stride 15, with observations at the original 30 Hz.

## Training statistics contract

`training-statistics.json` is produced only after all 20 matches pass. It merges the 14 training matches in replay-ID order and records their source hashes. Validation/test observations contribute no fitted moments or action frequencies. The tests explicitly change held-out values and verify that the training fit is unchanged.

The versioned `data05-raw-numeric-v1` recipe fits raw finite values for elapsed time, own metal/energy fields, own unit position/health/build/capture/queue fields and current non-own LOS positions. Unknown or hidden values stay masked and do not enter moments. A consumer computes `(x - mean) / scale`, using the saved population standard deviation; constant or absent features use scale 1. Each eligible human snapshot contributes once, and each eligible unit occurrence contributes once to unit fields. These correlated observations are not independent examples. The capped own queues may truncate longer queues; per-match counts record occurrences at the cap.

Non-own health and other privileged properties are excluded from this fit. This release uses DATA-01's legacy allied/current-LOS observations. It does not certify the separate unfinished DATA-03 player-property contract. Diagnostic callbacks are evidence rather than policy features.

Action frequencies distinguish original order packets from expanded command rows and requested unit applications. They count original requested actions strictly inside the preterminal match interval; they do not assert successful execution. Unsupported packet families must not be converted into idle labels. Numeric build IDs apply only to the pinned game version.

For composition reporting, early/middle/late mean equal temporal thirds of each actual preterminal match. They are time intervals, not inferred economic or combat milestones.

## Filtering, representation and supported claims

The processed census contains 841 normally ended human duels from 6,809 archive entries on September 20–22. Engine filtering leaves 838, pinned-game filtering 386, and the five-minute cutoff 361. All 361 source downloads were revalidated against compressed and decompressed hashes and engine game IDs. No duplicate was found within this pool. Matching archive IDs and embedded game IDs is evidence about this pool, rather than proof that every external archive recording is unique.

The first 20 are a deterministic duration/skill/split-stratified selection with map caps, rather than a random sample of every BAR mode. They cover 14 maps and approximately 6.05 match-hours. No Legion player appears in these 20. Only this set is scheduled for runtime playback/extraction/validation. The other candidates remain explicitly unattempted at those stages; successful decoding alone is not counted as validated extraction.

Version compatibility excludes 452 duels and restricts the pinned game to roughly 35 hours of archive time. The short-game cutoff excludes 25 matches, including early surrenders. These choices narrow the distribution before extraction. Interrupted local attempts are retained separately, with their missing termination evidence recorded; they must not be interpreted as incompatible matches or silently replaced by easier successes. The final stage ledger and corpus summary must show whether any frozen selected match ultimately failed or was replaced.

The primary split can evaluate unseen complete matches within the same brief date range and pinned engine/game version. It cannot establish generalization to new players, versions, weeks, other modes or unrepresented factions. Among the 93 held-out accounts in the eligible pool, 61 also occur in training. Routine evidence contains aggregate skill/faction metadata and replay IDs, without player names or account IDs. A player-held-out, map-held-out or later-version split would test a different claim; the issue makes an additional harder split optional.

## Reproduce processing and acceptance

Python 3.10+ is sufficient for archive restoration and the offline analysis. Capturing also requires the pinned engine, exact game pool and selected maps. Runtime asset preparation and download commands are in the scripts; runtime checks independently verify engine-reported map/mod checksums and desynchronization errors. Asset presence alone does not establish compatibility.

Captures must use the documented [limited serial service](resource-controls.md). Never run the engine or full raw-data processing unbounded or concurrently with another capture. On this workstation the protocol uses one worker, at most 8 GiB memory, no swap, 1.5 CPU cores and idle I/O. It stops on failure and publishes each validated match before starting another.

After capture has finished, the serial pipeline runs:

```bash
python3 scripts/analyse_data05.py --aggregate
python3 scripts/package_data05.py --finalize
python3 scripts/report_data05.py
```

The full offline acceptance command is:

```bash
python3 scripts/audit_data05_release.py \
  --restored output/data-05/acceptance-restored \
  --out evidence/data-05/completion/acceptance-audit.json
```

Run that command in a resource-limited service after capture stops. It restores and hashes all original files, independently verifies coverage and source pairs/groups, reproduces per-match analysis and the training-only fit, checks actual history boundaries and reconciles all 841 stage records. A fresh checkout from GitHub must pass the same audit before the release is reported delivered. The audit rechecks saved runtime compatibility evidence; it does not claim a second engine execution for every match.
