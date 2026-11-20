# Adding a second game version: unit IDs and what else changes

Branch `data-version-adapt`, built on `team-a` at `4992ab5`. Measured November 20, 2026. Nothing here ran the engine; every claim below is checked against replays, the game source, or the captures already published in `native-v1`.

## Result

| Question | Answer |
|---|---|
| Second version studied | `test-31479-433a460`, live Oct 1 to Oct 6, same engine 2026.07.04 |
| Usable human duels on it | 1,560 (483.4 match-hours, 127 maps), all downloaded, no duplicates |
| Do unit IDs differ between the two versions? | Not for a standard match. Yes when Legion or extra-unit options are on |
| Do unit IDs differ inside the pinned version? | Yes. 69 of the 361 pooled matches, and 3 of the 20 released ones, use a different table |
| Do custom command IDs differ? | No. They are fixed numbers in one file that is identical in both versions |
| Extra download to play the second version | 689 pool files, 19.7 MB, on top of the pinned package |

## How the engine numbers units

The engine numbers unit types 1..N in byte order of unit name, over the units the game loaded for that match. Build commands use the same number: command ID -405 means "build unit type 405".

Which units load is decided per match by `gamedata/unitdefs.lua`, from the lobby's mod options:

| Match options | Units loaded (pinned version) | Example: `cormex` is ID |
|---|---:|---:|
| Standard | 587 | 405 |
| Legion faction on | 832 | 410 |
| Extra units or scavenger units for players | 940 | 464 |
| Ruins on, or all units forced (adds a `_scav` copy of every unit) | up to 1,999 | not measured |

So a unit ID means nothing without the match's options. The version only matters on top of that.

## The released twenty already mix two tables

Three released matches have extra-unit options on: `f4e1b16a…` (test), `aa70b26a…` (train) and `cb99b26a…` (validation). Their IDs follow the 940-unit table; the other 17 follow the 587-unit table.

This is confirmed from the published captures, not only predicted. In the restored `f4e1b16a…` capture each player's first own unit has `defID` 344, which the 940-unit table names `corcom`. In the restored `326cb16a…` capture the commanders are 52 and 303, `armcom` and `corcom` in the 587-unit table. Read with the 587-unit table, 344 would be `corexp`, a different unit.

Anything that treats `defID` as a category across these 20 matches is mixing two vocabularies. That includes train-only unit statistics keyed by `defID`. Evidence: `state-check-test-31368-8379d65.json`.

## The mechanism

Three pieces, all on this branch.

1. `scripts/unit_manifest.py` runs a version's unit files in Lua and writes every unit name with its file path. It needs Lua (`lua`, `luajit`, or the `lupa` package) and is run once per version. The two manifests are committed, so nobody has to rerun it for these versions.
2. `scripts/unit_registry.py` (standard library only) reads a replay's start script, applies the game's loading rules to the manifest, and gives that match's ID table. It translates IDs to names, to another match's IDs, and to a fixed vocabulary.
3. `evidence/version-adapt/unit_vocabulary.json` is the fixed vocabulary: 2,001 names, index never reused or moved. A new version only appends. The second version appended two names.

```bash
# one match's table
python3 scripts/unit_registry.py table --manifest evidence/version-adapt/units-test-31479-433a460.json --demo X.sdfz
# add unit names to decoded build commands
python3 scripts/unit_registry.py annotate --manifest M.json --demo X.sdfz --commands decoded/commands.jsonl --out named.jsonl
# check predicted tables against a folder of replays
python3 scripts/unit_registry.py validate --manifest M.json --out report.json demos/*.sdfz
```

The registry refuses a version whose `unitdefs.lua` or `unitdefs_post.lua` hash it has not seen, because the loading rules live in those files. Both files' rules are the same in the two versions studied.

## How the tables were checked

A wrong table shifts IDs, which turns real build orders into units that no builder offers. The check counts build orders that name a unit some builder lists.

| Version | Match options | Matches | Build orders | Named a buildable unit |
|---|---|---:|---:|---:|
| Pinned | Standard | 292 | 253,414 | 253,414 (100%) |
| Pinned | Legion on | 31 | 19,478 | 19,478 (100%) |
| Pinned | Extra units | 38 | 279,892 | 252,801 (90.3%) |
| Second | Standard | 1,280 | 977,282 | 977,267 (100.0%) |
| Second | Legion on | 151 | 125,386 | 125,384 (100.0%) |
| Second | Extra units | 129 | 429,904 | 368,305 (85.7%) |

The 15 misses in second-version standard matches were inspected in four matches; there they are commander effigies, which the evolving-commander option adds to build menus.

The extra-units rows are weaker evidence. Those options add units to build menus in post-processing, which the manifest's raw build lists do not show; the largest misses are the tier-2 nano turrets `armnanotct2` and `cornanotct2`. For those matches the supporting checks are: in the 102 second-version matches without `tweakdefs` or scavenger copies, 373,023 of 373,026 orders fall in the player's main faction, and the one restored capture agrees.

The shift between versions is real and detectable. Scoring 60 second-version Legion matches with the pinned version's table drops 854 of 48,446 orders out of any build menu; with their own table all 48,446 fit. Evidence: `cross-table-check.json`.

## What differs between the two versions

| Area | Pinned to second | Effect |
|---|---|---|
| Unit list | `corobligator` added (scavenger folder); `legmext15` moved from the Legion folder to the scavenger folder | Standard table identical. Legion-on: 137 IDs change, from 696 up. Extra-units: 452 IDs change, from 489 up |
| Unit stats | 75 of 970 unit files edited, plus `alldefs_post.lua` and `weapondefs_post.lua` | Same unit, different numbers. Not measured per stat yet |
| Custom commands | `modules/customcommands.lua` unchanged | None. All 14 custom command IDs seen in 1,560 replays are in that table |
| Mod options | `modoptions.lua` unchanged | None |
| Rule scripts | 106 edited, 5 added, 11 removed | Unknown without playback |
| Widget loader | `luaui/barwidgets.lua` changed its garbage-collection handling | Capture timing and memory may differ; user-widget loading path looks unchanged |
| Demo format | 1,560 of 1,560 decode with `parse_bar_demo.py` | None |

## What else has to change to run the second version

1. **Play one match back.** This is still untested and is the real gate. It needs the Linux engine. Package `21d811479d595f676f98b3f4ed5371d0.sdp`, sha256 in `versions.json`.
2. **Remove the hardcoded version.** Eleven scripts name `test-31368-8379d65` or its package: `run_data05_match.py`, `run_data01.py`, `prepare_data05_assets.py`, `report_data05.py`, `build_player_observations.py`, `benchmark_capture.py`, `run_visibility_probe.py`, the three controlled-visibility scripts, and the `census_replays.py` default. They should read the version and package from a row in `versions.json`.
3. **Export the engine's own table once per run.** `lua/bar_unit_table_widget.lua` writes it; `unit_registry.py check-export` compares it with the prediction. The widget has only been run against a mock, never on the engine.
4. **Store names or vocabulary indices, not raw IDs.** Applies to `defID` in observations and to build command IDs. Queue entries inside unit state carry command IDs too.
5. **Decide which matches are in.** See below.
6. **Redo normalization statistics** over the combined train set, since 75 unit files changed.
7. **Download 127 maps** for the full second-version pool, or fewer for a subset.

## Which matches to keep

Options change more than IDs. In the pinned pool only 253 of 361 matches have every gameplay option at its most common value. The rest change start resources, build ranges, unit limits, banned unit classes, and so on. Evidence: `modoption-spread-test-31368-8379d65.json`.

`tweakdefs` is arbitrary Lua that edits the unit table. It appears in 18 pinned and 24 second-version matches, and 101 build orders in those matches point past the end of the predicted table, so it did add units. Those matches should be dropped unless the engine export is used.

Taking only matches with an exact table and standard unit options gives 279 pinned plus 1,279 second-version matches, 1,558 in total. That clears the 1,000-match target with two versions and one ID table.

## Limits

- No playback on the second version. Everything about extraction there is unverified.
- The loading rules are a hand transcription of two Lua files. The engine export in step 3 is the ground truth and has not been collected.
- The engine also drops a unit whose model file is missing. That rule is not modelled; the build-order check found no sign of it in standard or Legion matches.
- Scavenger-copy tables (ruins on, all units forced) are covered by only 7 matches without `tweakdefs` across both pools; treat them as lightly checked.
- Weapon and feature type IDs are not covered. The current captures do not store them.
- The second-version pool has not been split or sampled. `data05-split-v1` hashing would apply unchanged.

## Reproduce

```bash
git clone --filter=blob:none https://github.com/beyond-all-reason/Beyond-All-Reason.git bar
git -C bar checkout 433a460
python3 scripts/unit_manifest.py bar --game-version test-31479-433a460 --out evidence/version-adapt/units-test-31479-433a460.json
python3 scripts/census_replays.py --start 2026-10-01 --end 2026-10-06 --game "Beyond All Reason test-31479-433a460" \
  --cache output/version-adapt/cache --out output/version-adapt/census
python3 scripts/download_replays.py --manifest output/version-adapt/census/manifest.csv \
  --demos output/version-adapt/demos --out output/version-adapt/downloads
python3 scripts/unit_registry.py validate --manifest evidence/version-adapt/units-test-31479-433a460.json \
  --out evidence/version-adapt/validation-test-31479-433a460.json output/version-adapt/demos/*.sdfz
python3 tests/test_unit_registry.py
```
