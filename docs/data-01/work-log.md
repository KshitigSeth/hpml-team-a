# DATA-01 running work log

This log records methods, observations, failures and decisions while implementing issue #1. Dates use the user's November 5, 2026 work session. The issue remains open pending user approval. Work is on branch `team-a` (Git metadata required sandbox escalation to create the branch).

## 1. Baseline and asset preflight

- Read README, prototype README, reproduction/results/semantics docs, all extraction scripts, Lua exporter, frozen evidence and tests. Confirmed issue #1 directly through GitHub; it is open and tagged `team:a`.
- Ran `python3 -m unittest discover -s tests -v`: both original tests pass.
- Existing proof covers only frames 0–1800. Exporter defaults to 2,000 diagnostic events and neither quits nor records explicit completion. Joiner keeps all states in RAM and silently excludes out-of-range commands.
- Host has Python, curl, GNU time, about 28 GiB memory and ample free disk. No 7-Zip was on PATH. Downloaded official standalone 7-Zip 25.01 into ignored `runtime/7zip`; no system package changes.
- Sandbox DNS blocked downloads. Retried network operations with explicit escalation. Engine and replay downloaded from the pinned reproduction URLs. SHA-256 matches `evidence/provenance.json` for both.
- Extracted engine; shared-library inspection found no missing dependencies. Prepared isolated `runtime/data`. Downloaded pinned map and requested exact BAR package with `pr-downloader`; pool verification will follow.
- Ran parser separately under GNU time. It reproduced 2,802 command records / 860 order packets, first GAMEOVER frame 21,642, second GAMEOVER 21,644, and final replay frame 21,788. The 146-frame trailing interval must not be confused with the active match.
- Read pinned engine `rts/Game/Game.cpp`: SimFrame increments frame from -1, dispatches GameFrame before unit/projectile/LOS updates, then dispatches GameFramePost. GameEnd dispatches GameOver once. Two guessed network-source paths returned 404; NOTICE.md provides the correct `rts/Net/NetCommands.cpp` path.

## 2. Implementation method

Use original packet commands as labels and preserve F-1 phase semantics. Keep game-over and diagnostic audit events separate from player observations. Validate expected frame bounds independently from the capture, explicitly classify every command, and compare independently executed captures without numeric tolerance. Keep raw engine assets, player startscript and large captures in ignored runtime/output directories. Store compact, sanitized evidence under `evidence/data-01`.

### Terminal semantics source finding

Pinned `rts/Net/NetCommands.cpp` lines 1257–1260 explicitly drop recorded GAMEOVER messages because the engine computes termination itself. Therefore recorded GAMEOVER packet frame and reconstructed GameOver callback frame are distinct evidence. Implementation records the callback but continues sampling to the independently decoded first GAMEOVER packet frame; a callback alone cannot prematurely truncate the capture. Full-match completion requires the observed callback and the intended sample endpoint. Frame-limit or shutdown without these conditions remains incomplete.

### Validation and join implementation

- Reworked joining to keep byte offsets for state rows and load state payloads only for actual commands. Retains an O(frame-count) index; does not claim fully constant memory or solve DATA-06 scaling.
- Writes every original command and its outcome, including pregame/frame-zero, post-endpoint, unmapped players and missing predecessors. Same-frame groups retain packet/command order; reversed inputs fail explicitly.
- Added raw-capture validation against decoded first GAMEOVER, per-human-team frame coverage with exact missing ranges, duplicates, ordering, malformed rows, completion and command accounting. Short baseline has an explicit 1800-frame endpoint.
- Added exact canonical comparison: sort JSON object keys and unit-set enumeration by ID only. Queue/action order and all numeric values remain exact.
- Added an isolated run driver using GNU time per stage and a timeout watchdog, separate logs/manifests/settings and checksums. Added transition selection that corroborates death using a privileged callback and visibility loss using the owner's observation rather than interpreting every disappearance as death.
- Fourteen tests now pass, including original fixtures, truncation, absent teams, malformed/duplicate rows, absent completion, frame-zero/postgame accounting, strict earlier state selection, command order and comparison sensitivity.

### Resource and privacy decisions

The run driver enforces the frozen replay/map/package hashes, logs every stage command, captures GNU time's wall/user/system time and peak RSS, and stores output sizes and hashes. Each capture uses fresh settings, Lua files and engine logs while sharing asset inputs. Diagnostic callbacks no longer duplicate the entire prior state payload into both audit and engine logs; the referenced state frame remains available in the raw state file. No player observation fields changed. Destruction events are a separate audit-only stream. Raw player metadata remains local.

The full capture intentionally samples to recorded first GAMEOVER, not the last trailing replay frame. Per-unit callbacks have a 100,000-event budget and an explicit dropped-event counter. A frame-limited short reproduction closes cleanly with `reason=frame_limit`; full validation requires `reason=game_over` and independent coverage, never just exit code 0.

### Engine preflight

`spring-headless --sync-version` returns exactly `2026.07.04`; driver now checks the executable's sync version as well as replay and asset hashes. `--help` confirms `--only-local` disables network listening sockets, matching the existing launcher. Map SHA-256 matches the original pin. Game pool download is ongoing; no runtime success is claimed before pool verification and real playback.

### Pinned game-end behavior

Inspected the verified package-index entry `luarules/gadgets/game_end.lua` (MD5 `939cc9e424f059c9792d19d5b66765bd`) from the local pool. Its GameFrame method grants global LOS to winners during the game-over sequence, then invokes Spring.GameOver at the configured frame. Terminal player observations may therefore reflect game-granted end-of-match visibility. This is documented rather than relabeled as ordinary fog-of-war behavior. Exact raw records and frame numbers remain available for downstream exclusion decisions.

## 3. Verified assets and first runtime experiment

Game downloader completed successfully. Unlike the historical proof, this download needed no repairs: `verify_pool.py` verified all 18,518 entries / 3,386,675,972 decompressed bytes with zero failures. Preserved the initial validation report. All four frozen input hashes now match. Started the short capture with the documented `run_data01.py ... --out output/data-01/baseline --short` command; actual engine outputs will determine the next steps.

### Short-capture result and validator correction

The real short capture reproduced every frozen count: 5,403 total rows, 3,602 human rows, 1,801 contiguous frames per team, 36 paired records, 19 player/frame groups and no missing joins; 40 diagnostic callbacks, none dropped. Its engine log has matching map/game server/client checksums and no desync warning.

Initial validation failed because I incorrectly required `timeSeconds == frame/30` in Python double precision. Inspection of raw frame 1 showed `0.033333335071802`, the engine's single-precision Lua result. Corrected only timestamp-consistency validation to the float32 relative rounding bound `2^-23` with a `1e-12` serialization floor; frames remain authoritative and raw capture comparison still has **no tolerance**. Added a regression test accepting float32 timestamps and rejecting an actual time offset. Revalidated the existing baseline successfully without rerunning or modifying raw engine output. Original failed driver/validation history is recorded here; stage metrics remain independently available.

Added engine-log audit requiring matching map and game checksum records and no reported desync. Logs may encode embedded newline/tab characters; audit supports both encodings. A mid-run infolog read was incomplete due to buffering; the finished log passes. Preserves content warnings separately instead of calling the log error-free. Seventeen tests pass.

Started full-a followed sequentially by full-b in independent runtime directories, avoiding simultaneous engine contention in timing measurements.

### Frozen-record parity

Compared the finished baseline against the original first-minute summary: all seven selected count/accounting fields match. Also selected the three original example pairs by `(packet_index, command_index)` and compared complete canonical pair records: all three match exactly, including state payloads. Stored the comparison in `evidence/data-01/baseline-comparison.json`. Reassembled the baseline metrics/artifact index from the original independent stage measurement files after the timestamp-validator correction; no engine measurements were rerun or substituted.

## 4. First complete-match result

full-a completed and passed raw-frame, command-accounting and engine-log validation. Each human team (and Gaia separately) has exactly 21,643 frames, 0–21,642 inclusive; no missing, duplicate, malformed or out-of-order records. All 2,802 decoded commands join to F-1; 860 original packets produce 534 player/frame groups. No command was excluded. The audit recorded 3,309 per-unit callbacks with zero dropped events, so the original 2,000-event default would indeed have truncated diagnostics.

Reconstructed GameOver occurred at 21,637; first recorded GAMEOVER is 21,642. The five-frame notification difference is accounted for rather than forcing these two distinct events to agree. Capture continues to the independent recorded endpoint; trailing replay frames through 21,788 are outside this match boundary. No synthetic post-terminal observation is added.

Measured full-a: decoder 0.10s wall / 23,068 KiB peak RSS; playback/export 251.58s / 5,970,216 KiB; join 9.53s / 28,044 KiB. Raw observations are 1,095,904,500 bytes. GNU time includes loading, recorded pregame and teardown in playback; requested speed 20 is not achieved end-to-end speed. Complete metrics include user/system CPU and per-stage output bytes.

Engine map/game checksums match and no desync is reported. The log is not warning-free: pinned game content has deprecated configuration, missing feature/model references, texture/shadow and sound warnings. Full playback also reports emergency Lua garbage collection 14 times at the engine's 1.2GB LuaRAM threshold. No capture frames or audit events were lost. Preserve these counts in the engine audit and discuss their performance/semantic limits; do not hide them or alter external game assets to silence them.

full-b began after full-a, using separate data/config/log paths and the same capture/join implementation and pins. Transition-inspection code was adjusted to use integer frame indices for Python range traversal (Lua serializes frames as floating-point numbers) and to retain the complete original order packet alongside expanded commands; this analysis-only change does not execute during capture.

## 5. Independent repeat

full-b also passes every coverage, joining, completion and engine compatibility check. It has the same 21,643 frames/team, 2,802 pairs, 534 groups, 3,309 callbacks, zero dropped callbacks and GameOver frame 21,637. Measurements: decode 0.09s, playback 255.44s, join 9.60s; full stage CPU/RSS/output values are in its metrics file.

The artifact manifests show identical **raw SHA-256** for the 1,095,904,500-byte observation files, decoded command files, paired records and action groups. Only incidental engine-log metadata changes playback directory totals by 29 bytes. Verified all eight capture/validation/launcher source files against their per-run fingerprints; both match the reviewed current implementation. Added a packager to copy compact numeric evidence, perform canonical comparisons and select transition evidence after engine measurements finish. This analysis is outside the measured engine runs.

## 6. Canonical comparison and transition investigation

Canonical comparisons pass with zero differing rows: 64,929 states, 2,802 pairs, 534 groups and 2,802 decoded commands. No numeric tolerance or removed fields were used.

The first packager attempt intentionally failed because its scene selector found only four transitions. It assumed a UnitDestroyed callback would coincide with removal from the unit list within one frame. Investigating unit 1568 showed health 11.0743 at frame 5901, a UnitDestroyed callback at 5901, then health -5.6795 from frame 5902 onward while the unit remained in the list during its death animation. This is actual engine lifecycle behavior, not a missing state or a join failure. Corrected the selector to corroborate the positive-to-nonpositive health transition using the audit callback and record eventual removal separately. Added positive owner-health corroboration to the visibility example. No replay, state, command or measured engine output was modified, and no engine rerun is needed for this analysis correction.

### Five transitions and final evidence review

Final scene selection succeeds for all five cases. Construction: player 1, packet 897 / frame 5, definition 405, unit 25562 first exported at 106 and complete at 292. Group movement: player 1, packet 12185 / frame 6856, three recipients still alive and moving at 6886. Combat: player 0's packet 10253 / frame 5788 ATTACK request, unit 1568 losing health at 5844. Death: that unit's callback at 5901, nonpositive health at 5902 and eventual removal at 5941. Visibility: team 0 sees enemy 24502 enter at 5668 and leave at 5762 while its owner still observes it alive.

Improved the movement selector to require recipients alive at both endpoints, avoiding a first candidate where one recipient died during the window. Added the first construction appearance, original full packets, attack-target IDs in focused state excerpts, and the raw privileged destruction callback. Kept ownership/privileged records clearly labeled. Re-ran the analysis selector after these analysis-only enrichments; raw captures and engine metrics are untouched. Independently checked the generated excerpts for construction progress, positive-health group displacement, combat damage, fatal event versus cleanup, nonfatal LOS loss and exact F-1 references. Stored the checks in `review-checks.json` and wrote human-readable annotations in `docs/data-01/transitions.md`.

Final packaging includes per-run manifests, metrics, artifact hashes, coverage reports and sanitized engine audits, plus frozen baseline parity, verified input provenance, canonical comparisons, five transition JSON files and analysis-source hashes. Full raw runs stay in ignored `output/data-01`, with external assets in ignored `runtime`. Reviewed the evidence intended for the repository for raw player-name leakage; none of the replay participant names appear in it.

## 7. Final validation and handoff

- `python3 -m unittest discover -s tests -v`: **17 tests pass**; saved machine-readable result in `evidence/data-01/test-results.json` and full local output in `output/data-01/final-tests.log`.
- `python3 -m py_compile scripts/*.py`: passes.
- `git diff --check`: passes.
- Both complete-match validators and engine compatibility audits pass.
- Four independent-run canonical comparisons have zero differences, and the corresponding raw files also match byte-for-byte.
- All five transition evidence checks and capture-source fingerprint checks pass.
- No unexplained complete-match frame/join/repeat mismatch remains. Reported limitations include terminal timing/visibility, lingering dying units, pinned content warnings, Lua GC pressure and the existing observation/action coverage limits.

The branch is `team-a`. No GitHub issue state, comment, push or PR has been changed. The implementation and deliverables are ready for user review; issue #1 remains open as requested. A second human reproducer has not been claimed—both engine runs were automated on this host. Human review/independent-machine reproduction and approval to close remain the handoff activities, not fabricated completed work.

## 8. User-requested final issue audit

Reread the live GitHub issue without changing its state. Added a requirement-by-requirement audit in `docs/data-01/audit.md` and a repeatable independent auditor, `scripts/audit_data01_deliverables.py`.

The auditor verifies all 42 indexed artifacts by bytes and SHA-256, reconstructs raw frame sets, checks all 5,640 baseline/full-run pairs against original commands and actual F-1 state payloads, verifies all 1,087 groups and every-command outcome conservation, checks callback/completion accounting, and reconciles each reported measurement with the original stage file and recomputed output size. It also matches every transition excerpt to raw state rows, original packet/order records and privileged audit events. The completed audit passes and is saved as `evidence/data-01/final-audit.json`.

A fresh command-only decode into `output/data-01/audit-redecode` reproduces the measured command and packet files exactly. This does not replace original decoding measurements or rerun the engine unnecessarily.

Corrected three audit findings: made setup commands self-contained with consistent replay paths and explicit hash verification; added a real owner order/F-1 observation as privileged context for the visibility example; and qualified previously overconfident causal wording about the five-frame game-over offset and construction placement height. The five-frame offset's exact cause and the 0.1440125 height difference remain documented rather than claimed resolved. Earlier work-log descriptions of notification timing should be read as an interpretation, not a proven upstream cause.

All five examples now include an original order and issuing-player earlier input, with `paired_view_team` distinguishing owner context from the observing team. Independent excerpt verification passes. No raw capture, measured timing, original manifest or original artifact hash was changed by these corrections.

Final audit checks: 17 tests pass again (0.023s reported by unittest); Python compilation and whitespace checks pass; six reproduction Bash blocks pass `bash -n`; local documentation links exist. The requirement matrix states the remaining human review, publication and issue-closure boundary explicitly. GitHub issue #1 remains open; all changes remain local on `team-a`.


## 9. User authorization to publish and close

The user explicitly approved committing and pushing the changes, resolving GitHub issue #1 and linking the implementation commit. This supersedes the earlier hold on closure. Publication uses branch `team-a`; the issue closeout comment will link the pushed commit, results, reproduction guide and final audit. Large raw captures and external assets remain ignored local artifacts. No second-machine or teammate reproduction is claimed.

## 10. GitHub data handoff, November 13, 2026

The user now requires specified deliverables to be present in Git and on GitHub. This supersedes the earlier local-only handling of the data deliverables. Fetched all current remote branches and pulled `team-a` with fast-forward-only semantics; the issue #1 implementation was already current at `8d6792b`. Later DATA-02/03 and DATA-05 work has not replaced the original DATA-01 pipeline.

Published-data preparation retains the exact original observations, decoded packets/commands, pairs/groups, command outcomes, diagnostic JSONL, summaries, manifests, validation reports and stage measurements for baseline, full-a and full-b. GitHub rejected the initial Git LFS upload because the repository exceeded its LFS budget; that unpublished attempt was replaced with lossless gzip archives in ordinary Git. The restore script verifies original sizes and SHA-256 before publishing restored files and never overwrites changed existing files. An explicit ignore allowlist keeps unrelated runtime output out of Git. Original identifying startscripts and engine logs remain local; the existing name-free `examples/player_teams.txt` provides the mapping needed by consumers. Added download, checksum, validation and loading commands under `output/data-01/README.md`, plus a repository deliverable policy in `AGENTS.md`.

The previous raw-file audit passed again across all 42 indexed artifacts, all 5,640 pairs and 1,087 groups. The publication auditor excludes only the newly added gzip mirrors of named original JSONL artifacts when recomputing historical stage output sizes; original stage files and measurements remain untouched. The expanded suite has 21 passing tests, including corrupt-download and no-overwrite restoration checks. Publication does not rerun the engine or change the legacy visibility semantics. GitHub upload and fresh-download verification are the completion checks for this handoff.
