# DATA-05: replay census and whole-match split

Issue [#5](https://github.com/Na00s/hpml/issues/5), branch `data-05-census`, built on the DATA-01 commit `8d6792b`. Measured November 12, 2026.

This is the November 12 census report. Its original counts and frozen inputs are retained below. Playback, extraction, train-only statistics and release acceptance are tracked in the [completion report](completion.md); completed data checkpoints have [restore instructions](../../output/data-05/release/README.md).

## Result

| Stage | Replays |
|---|---:|
| Archive replays of every kind, Sep 20 to 22 | 6,809 |
| Human duels that ended normally | 841 |
| On engine Recoil 2026.07.04 | 838 |
| On game `test-31368-8379d65` | 386 |
| At least five minutes long | 361 |
| Downloaded and structurally complete | 361 |
| Left after duplicate removal | 361 |

The 361 matches hold 119.6 match-hours, or 239.2 player-hours, across 81 maps.

The date range is three days because the pinned game version was only live from Sep 21 10:11 UTC to Sep 22 21:21 UTC. Sep 20 and the rest of Sep 22 are margin. The 452 duels rejected for game version are on the versions either side of it. A separate census of Sep 19, Sep 23 and Sep 24 (889 duels) found none on the pinned version.

## Duplicates

No two files share a compressed hash or a decompressed hash. Every archive ID equals the 16-byte game ID in the demo header, 361 of 361, so one match cannot appear under two archive IDs within this pool.

## Split

A match's split depends only on its replay ID:

```
x = first 8 bytes of SHA-256("data05-split-v1:" + replay_id), as a fraction
x < 0.10 test, x < 0.20 validation, otherwise train
```

Both player perspectives and every history window of a match share one split. Adding matches later never moves an existing match.

One exception. The DATA-01 match `d2b6b16a…` was already used by the B01 and B02 fixtures. The hash alone put it in test. It is forced to train, because a match everyone has inspected cannot be held out.

| Split | Matches | Match-hours | Maps |
|---|---:|---:|---:|
| Train | 297 | 97.62 | 78 |
| Validation | 26 | 9.45 | 18 |
| Test | 38 | 12.52 | 17 |

The shares are 82 / 7 / 11 percent. The rule targets 80 / 10 / 10 and the gap is sampling noise at this size.

## First 20 matches

`evidence/data-05/v0_matches.csv` lists them: 14 train, 3 validation, 3 test, 6.05 match-hours. The pick is deterministic. It takes the DATA-01 match first, then walks the candidates in a fixed hash order and accepts a match while its split quota, its duration-by-skill cell (at most 3 of 9) and its map (at most 2) have room.

All 20 decode with `parse_bar_demo.py`: 346,020 command records, and each decoded end time is within 0.34 s of the archive's duration.

They need 14 map files. DATA-01 has one, `great_divide_v1`. The other 13 are named in `split_summary.json` under `first_release.maps_needed`.

## What this test set can and cannot support

It can support claims about unseen matches from the same day and a half, the same game version, and largely the same players.

It cannot support claims about new players, other game versions, or other weeks. 287 distinct accounts appear. Of the 93 that appear in validation or test, 61 also appear in train. One account plays 24 matches. Legion fills 34 of 722 player slots, and none of the first 20 has a Legion player.

The `frames` column in the split manifest is estimated from the archive's duration at 30 Hz. For the 20 first matches it is within 10 frames of the decoded game end. The loader must use the real frame range of each extracted match.

The five-minute minimum removed 25 matches. That cut is a setting (`--min-seconds`), not a finding, and it drops early surrenders.

## Game versions

The pinned version is one of at least 45 seen between Sep 21 and Nov 12, all on the same engine. Reaching 1,000 matches needs more than one. Two findings matter for that:

- Unit type numbers shift when a unit is added. Build IDs 404, 505 and 244 on the Sep 11 version are 405, 506 and 245 on the pinned version. The exporter needs to write an ID-to-name table per match before versions are mixed.
- `parse_bar_demo.py` decoded 36 of 36 replays across six game versions on this engine. Playback on a second game version has not been run.

Evidence: `versions_since_pinned.json`, `build_id_histograms.json`, `cross_version_decode.json`, `unit_stat_changes.json`.

## Reproduce

Python 3.10+, standard library only. Run from the repository root. Outputs go to the ignored `output/data-05/`.

```bash
python3 scripts/census_replays.py --start 2026-09-20 --end 2026-09-22
python3 scripts/download_replays.py
python3 scripts/split_replays.py
python3 tests/test_census.py && python3 tests/test_split.py
```

The census cache under `output/data-05/cache` holds player names and account IDs from the archive. Keep it local. The files under `evidence/data-05/` contain no names, account IDs, countries or clans.

The archive is live, so a later census of the same dates can differ if replays are imported or removed. `census_summary.json` records the manifest hash for this run.

## Scope at the November 12 checkpoint

- Playback, extraction and validation for 19 of the 20 matches.
- Normalization and action-frequency statistics. Fit them on train only once features exist.
- A harder split, such as a held-out map or a later game version.
- A player-held-out test.
