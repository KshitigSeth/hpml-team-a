# DATA-01: validate one complete replay

Implementation plan for [issue #1](https://github.com/Na00s/hpml/issues/1), due November 6, 2026.

## Goal and current evidence

The project studies how observation history affects imitation learning and the cost of processing, training and serving a BAR policy. DATA-01 establishes a trustworthy complete-match input for that work.

The current pipeline is:

1. `scripts/parse_bar_demo.py` decodes original replay order packets without running the game.
2. `lua/bar_state_command_proof_widget.lua`, installed by `scripts/prepare_runtime.py` and launched with `scripts/run_replay.sh`, exports team observations during exact-version engine playback.
3. `scripts/join_state_commands.py` pairs an order at frame F with its issuing team's observation at F-1, preserving packet and command indices.

Existing evidence covers 60 simulation seconds of paired extraction and four complete command-only decodes. These are different claims. The two existing join tests pass locally; no engine execution was performed during this planning pass.

Use the original proof replay, `d2b6b16a453a0b1db4c263d5aa0bc683`, on Great Divide V1, with Recoil 2026.07.04 and BAR test-31368-8379d65. The frozen command-only summary reports first game-over at 721.4 seconds and 2,802 command records through that point. Recompute these values from the downloaded replay before using them as validation references.

## 1. Reproduce the existing baseline and pin inputs

- Obtain the assets using `docs/reproduce.md`; verify replay, engine archive, map and game-package hashes against `evidence/provenance.json`.
- Run `scripts/verify_pool.py` on the downloaded game pool even if the downloader reports success. The original download had truncated pooled files.
- Record the code commit, local changes, source URLs, actual asset hashes, executable/version information, hardware and settings in a run manifest. Preserve engine-reported replay/server versus client map and game checksums.
- Run the included example and existing tests. Then reproduce frames 0–1800 in a fresh isolated runtime and compare with the frozen first-minute summary: 1,801 frames per human team, 36 pairs and no missing joins.
- Give every capture a unique run directory. Asset files may be reused, but settings, engine logs, exporter files, decoder output and joined output must be isolated. Preserve raw output locally and commit only compact reviewed evidence.

Environment observed during planning: Python, curl and GNU time are available; neither `7z` nor `7zz` is on PATH. Engine, game assets and replay are absent from this checkout. Resolve the archive-extraction dependency and asset availability first. Downloads or dependency installation may require environment approval.

## 2. Make a complete capture verifiable

- Add explicit full-match capture configuration rather than relying on the default `BarProofMaxFrame=1800`. Derive the intended endpoint from the decoded replay, distinguishing the first GAMEOVER packet from the final recorded simulation frame.
- Audit the pinned engine's game-over callback ordering before defining the terminal observation contract. Record the game-over notification frame, last sampled frame, capture stop reason and whether each intended terminal sample was written. A frame budget or timeout must be reported as incomplete, not successful termination.
- Add a completion record and a controlled exit after outputs have been flushed and closed. Keep a wall-clock watchdog as a failure safeguard. The current widget finishes its cadence report after its frame cap or during shutdown and does not itself quit the engine.
- Set and record a suitable diagnostic event budget. The default `BarProofMaxEvents=2000` caps per-unit callback diagnostics independently of the state capture. Report truncation explicitly; callbacks remain diagnostic rather than action labels.
- Keep exporting states at 30 Hz. Record the requested playback speed and actual achieved speed; increasing playback speed does not change simulation timestamps.
- Check file-open/write failures and exporter activation. Surface missing spectator full view or early exporter shutdown as capture failures.

Deliverable: explicit capture settings, completion/termination metadata and a launcher procedure that preserves every run's outputs.

## 3. Validate full-match coverage before joining

Build a bounded-memory validation report over the raw JSONL. Establish expected bounds from the decoder and the documented exporter phase, independently of the state file's own maximum frame.

- Map active players to teams from the startscript; report human teams separately from Gaia and spectator entries.
- For each active team/player, report expected versus observed frame counts, first/last frames, missing frame ranges, duplicates, out-of-order records and malformed rows. Explain the inclusive frame-zero convention and terminal boundary.
- Reconcile first GAMEOVER, final replay frame, exporter completion and engine exit. A clean process exit or zero cadence gaps alone cannot establish complete capture.
- Partition every decoded command into explicit outcomes: paired, missing predecessor state, unmapped player, pregame/frame-zero, outside the intended match interval, or other explained exclusion. Account separately for postgame packets and preserve their raw records.
- Preserve the exact F-1 join and source order `(packet_index, command_index)`. Do not replace missing predecessor states with same-frame or later observations.
- Extend join reporting so exclusions remain visible. Currently commands with `frame <= 0` or beyond the maximum exported frame are silently skipped, and unmatched rows are counted but not written as an inspectable artifact.
- Add focused tests for truncation, duplicate/missing team frames, frame-zero and terminal commands, unmapped players, and preservation of multiple commands at the same frame. Retain the existing frozen-example and causal-alignment tests.

The present joiner holds states, pairs and groups in memory and repeats state payloads in output. Measure the one-match memory requirement before running it at full size. If it cannot finish within available resources, implement the smallest bounded-memory adjustment needed and verify parity against the existing examples and a short capture. General worker scaling remains DATA-06 work.

## 4. Run and measure each stage

Execute decoding, playback/export and joining separately under GNU time, saving machine-readable measurements and separate stdout/stderr logs. Record wall seconds, user/system CPU seconds, peak host RSS, exit status and output bytes for each stage. Distinguish requested speed from simulation-seconds-per-wall-second and include load/pregame time in playback measurements.

Run the validator on raw and joined output. Compare complete-match decoding with the frozen 2,802-command reference and explain differences. Require matching engine map/game checksums and inspect logs for desyncs, missing assets, widget errors and abnormal exits.

Deliverable: one complete measured run with stage metrics, a coverage report and an explicit discrepancy list. Do not extrapolate first-minute counts or performance into claimed full-match results.

## 5. Annotate five transitions

Select windows showing construction, group movement, combat, a unit dying, and an enemy entering or leaving vision. Save small evidence records and a readable explanation containing:

- match, player/team, frame and unit identifiers;
- original order packet and expanded command indices, recipients, parameters and queue options;
- the paired F-1 observation and relevant subsequent observations;
- the observable change, expected interpretation and remaining uncertainty.

Use separate evidence when a death or visibility transition has no directly attributable player command; do not invent a causal link. A unit disappearing from one player's observation can mean loss of vision rather than death. Where necessary, corroborate with the other player's own-unit record, engine diagnostics or a clearly separated audit event. Keep privileged evidence out of player observations. Command callbacks do not prove execution or acceptance.

Deliverable: five inspectable transition windows and annotations, including explanations for commands modified, consumed or rejected by game logic when relevant.

## 6. Repeat and package the result

- Repeat the same full replay in a second isolated run with the same pins and settings.
- Compare canonicalized state and action records keyed by team/frame and packet/command identity. Normalize JSON object ordering and unit collections only where their ordering has no semantic meaning. Preserve action order and queue order; exclude only documented run-specific metadata. Report numeric differences before introducing any justified tolerance.
- Publish a compact run manifest, complete-match summary, stage metrics, transition gallery, discrepancy report and a full-match reproduction guide. Link large raw files through their manifest and checksums instead of committing them.
- Have a teammate reproduce the key result using the written procedure; record what was actually rerun and any environment failures.

## Completion criteria

- A compatible engine reconstructs the chosen match through a documented terminal boundary, with matching map/game checksums and no unexplained desync.
- Every active player's expected frame range is accounted for. Missing/duplicate rows and command exclusions are zero or explicitly investigated and reported; unresolved issues remain visible.
- Every paired state precedes its target by the documented F-1 rule, and original command order is preserved.
- Five gameplay transitions are backed by inspectable source/state evidence.
- Decoder, playback and join costs are measured separately, and an independent capture produces equivalent canonical records or a documented unresolved difference.
- Another student can follow the reproduction instructions. Record the accountable owner and reviewer when assigned; do not infer assignments from this plan.

## Scope and execution order

Work in this order: asset preflight → tiny example and first-minute reproduction → capture/termination and validation changes → measured full match → transition inspection → repeat and report. Share a validated short segment with downstream teams as soon as it is available.

DATA-01 validates the existing observation subset. Comprehensive fields, fog-of-war semantics, exhaustive action-family auditing, corpus splits and multi-worker processing belong to DATA-02 through DATA-06. Report their known limitations here so this match is not presented as a complete human-observation or action-coverage solution.
