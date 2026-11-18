# DATA-03 controlled visibility suite

Status: implemented and locally tested; **not yet executed in the BAR engine**. No schema-v1 approval or issue closure is implied. The two original replay diagnostics remain separate evidence.

## Run on GCP SSH

Use the existing Linux x86-64 VM and its retained pinned engine/map/game assets. No GPU or new game download is required. Upload `bar-data03-controlled-tools.tar.gz` to your VM home directory, then run:

```bash
tar -xzf ~/bar-data03-controlled-tools.tar.gz -C ~/hpml
cd ~/hpml
python3 scripts/run_controlled_suite.py \
  --engine runtime/engine --assets runtime/data \
  --out output/data-03/controlled-suite-1
```

Use a fresh output directory for each attempt. The command verifies the engine and asset pins, verifies the game pool, packages an isolated dependency overlay, and launches two sequential games with seed 1701. The spectator game has three passive NullAIs; the actual-player game gives team 0 to the local player and keeps the other two teams passive. Team 2 shares team 0's alliance. Neither run modifies the original replay or base asset files.

The overlay inherits BAR's mod options. Its synced mutation gadget activates only with the explicit `data03fixture=1` startscript flag ; the unsynced capture probe rejects replay playback. The synced gadget intentionally has no replay-mode query, which is unavailable in that API scope. Artificial sandbox demos must stay separate from training replays. All generated game data is artificial and excluded from training. Startscript construction follows the [Recoil startscript format](https://recoilengine.org/articles/start-script-format/); the pinned engine run is the decisive compatibility check.

Each run ends at frame 1110. Eleven settled checkpoints check initial hiding, LOS entry, masked enemy-health intervention, radar-only detection, radar exit, reacquisition, hiding before destruction, outside-vision destruction with stale memory, a new contact, a no-shared-vision control, and allied-only visibility. The controller moves units and changes sensors; the validator checks the resulting engine observations. Terrain or sensor disagreements fail validation rather than silently changing the expected outcome.

The adapter receives only perspective-scoped capture rows. Privileged scenario logs select assertions and remain separate from policy features. The comparator requires matched seed/assets/overlay/components and selected world-audit values, then compares the two API traces after omitting numeric unit IDs and position-provenance labels. A world mismatch makes the equivalence result inconclusive. A pass applies only to this fixture; it does not establish archive-wide or rendered-UI equivalence.

## Inspect and return results

Download `output/data-03/controlled-suite-1/controlled-suite-results.tar.gz`. It contains manifests, start scripts, overlay archives, capture/log files, timing and validation results, with SHA-256 artifact indexes. It excludes shared asset symlinks. Failed engine runs retain their logs and stop the suite before starting the next game. Failures before preparation may only appear in terminal output; preserve that output too.

The summary is `suite-validation.json`; per-run assertions are in `spectator/validation.json` and `player/validation.json`. `perspective-comparison.json` is produced only after both runs pass. Even a complete pass leaves `schema_v1_approved=false`.

`--prepare-only` constructs both scripts without running the engine. Execution later requires a new output directory. Local synthetic tests and mocked Lua API responses verify the code's acceptance/rejection behavior, not actual engine visibility.

## Remaining completion gates

- Execute on GCP, inspect evidence, and fix any real launch/sensor incompatibilities with fresh, reproducible runs.
- Review actual-player APIs against the human/UI information boundary. The automated comparison omits numeric identity alignment; approve typed radar, reidentification, memory expiry, observed destruction and queue truncation policies explicitly.
- Cover any additional schema-v1 claims with separate scenarios. This fixture does not certify visible-death event extraction, arbitrary unit properties, hidden economy interventions, all radar-only lifecycles or asynchronous resets.
- Agree the shared contract with the supervisor and consuming teams, then test their actual normalizer/history-loader integration. The local history helper already enforces earlier-frame and single-perspective constraints; production integration remains pending.
- Save accepted engine evidence, record decisions and update the GitHub checkpoint/status. Keep DATA-03 open until these gates are satisfied.

## First GCP attempt and repair (November 9)

The imported `controlled-suite-20261109-212144` verified all 18,518 pool entries and completed the probe, but produced no controlled evidence. Infolog identifies a fatal initialization error in our synced gadget: `Spring.IsReplay` was nil. This aborted LuaRules loading, so the capture is not usable as scenario evidence. The fix removes the unsynced-only call from synced initialization; the fresh-startscript launcher and unsynced probe retain the capture boundary. An enabled-gadget regression harness now initializes with the actual API restriction (no `IsReplay`) instead of testing only the disabled branch.

The pinned [synced registration](https://github.com/beyond-all-reason/RecoilEngine/blob/2026.07.04/rts/Lua/LuaSyncedRead.cpp) and [unsynced registration](https://github.com/beyond-all-reason/RecoilEngine/blob/2026.07.04/rts/Lua/LuaUnsyncedRead.cpp) confirm the scope difference. A new GCP run is required; local repair tests do not certify the remaining physical scenarios.

The next attempt (`controlled-suite-20261109-212624`) reached the map guard and failed there. The old arbitrary width requirement also hid a coordinate bug: using one-quarter of the map width plus the 2600-unit ally offset can exceed the pinned map. Geometry now uses a 128-unit left margin, checks the entire 2600-unit corridor plus both margins, and logs no successful engine evidence until the scenario validator passes. Team 2's start X moves from 3500 to 2500. The Lua regression checks a 3072×4096 map and rejects a genuinely undersized map. Terrain/radar behavior still requires runtime validation.

## Controlled evidence accepted; queue comparison unresolved

Run `controlled-suite-20261109-213203` passed all eleven checkpoints in each mode (22 checks). Downloaded artifact hashes were verified, and both suites were revalidated locally. See [engine results](../evidence/data-03/controlled_engine_results.json) and [comparison review](../evidence/data-03/controlled_perspective_review.json).

Across 1111 matched frames, 33 differ (60–92). Every difference is an own starting-commander queue: actual player has a STOP command (id 0, empty parameters, tag 1), while spectator has an empty queue. All other compared unit fields and resources match. Privileged world auditing did not include queues, so the source of this difference is not established. The revised comparator reports `inconclusive_queue_state_not_audited`; it preserves failed equivalence rather than dropping queue fields. The next diagnostic must record synced queues/command provenance to distinguish different command state from different API exposure. No new engine attempt is needed merely to reproduce this existing report.

There are now 84 passing local tests. Controlled-engine execution is complete for these scenarios; queue parity, human/UI boundary review, broader schema claims and consumer approval remain pending.

## Queue diagnostic deployment

The next overlay records team-0 queue snapshots with cap 16 on every GameFrame, before and after our controller. It logs accepted team-0 `UnitCommand` events, including playerID/fromSynced/fromLua when the game handler forwards those arguments. These flags follow the [pinned engine call-in](https://github.com/beyond-all-reason/RecoilEngine/blob/2026.07.04/rts/Lua/LuaHandle.cpp#L1252); they cannot identify a specific Lua widget. The diagnostic is observational: it neither clears queues nor blocks commands. All privileged records remain in infolog, separate from player observations.

Upload `bar-data03-queue-diagnostic-20261109.tar.gz`, extract into `~/hpml`, then run the same suite command with a new timestamped directory. `queue-diagnostic.json` is included in the combined download even if API comparison fails. Missing per-frame records fail diagnostic completeness. The summary compares synced queue multisets across runs and matches perspective queues against same/neighboring-frame synced samples within each run. Timing matches are clues, not causation or equivalence certification. Engine callback ordering is not assumed to be identical across the gadget and unsynced capture.

Local validation: 87 tests pass, including changed queue state, retained command flags, missing/duplicate audit rejection and the actual Lua logging callbacks. These new diagnostics have not yet run in GCP. If the suite exits nonzero because the original queue difference persists, download its bundle anyway; the purpose of this run is to explain that difference.

## Queue discrepancy explained by command-state divergence

Imported `queue-diagnostic-20261109-214145` passed both controlled suites again. All artifact hashes were verified. All 33 differing captures (frames 60–92) exactly match their own run's same-frame synced queues, before and after the controller. Thus this observed queue discrepancy reflects different actual command state, not different queue visibility for the same state.

The player run alone accepted command ID 1 at frame 59 for the starting commander, with params `[0,0,0]`, playerID 0, fromSynced true and fromLua false. The pinned [engine command definitions](https://github.com/beyond-all-reason/RecoilEngine/blob/2026.07.04/rts/Sim/Units/CommandAI/Command.h) identify ID 1 as INSERT and ID 0 as STOP; the insertion precedes the extra queued STOP. These flags do not establish a specific widget or prove manual user input. The spectator run has no corresponding event. See [reviewed diagnostic](../evidence/data-03/queue_diagnostic_review.json).

The missing control is now identified: both runs must receive equivalent startup commands. A new controlled comparison should reproduce or prevent this INSERT consistently and retain queue assertions. Existing observations establish correct queue reporting in these samples, but do not certify full perspective equivalence or schema v1. The previously measured 22 scenario checks remain valid.

## Pinned dispatcher correction (November 13)

The VM's exact game handler and commands module were retrieved from the checksum-verified Rapid pool. The commands module unpacks INSERT parameters in-place, leaving an empty parameter table for STOP and passing the insertion position as tag. V2 incorrectly tested the original three parameters. The corrected fixture subscribes to STOP and checks its actual dispatched representation. Local regression executed the retrieved unpack function and handler AllowCommand body with the fixture gadget. Startup INSERT STOP was blocked, and direct STOP remained accepted. All 87 repository tests passed. The third engine comparison is pending.

## Verified matched-startup result (November 13)

Run `matched-startup-v3-20261113` passed all eleven checkpoints in both modes. The downloaded archive was extracted and every indexed artifact hash verified. Both scenario validators, the perspective comparator and the queue diagnostic were rerun locally. All 1111 frames match after the comparator's documented omission of numeric unit IDs and perspective provenance labels. There are zero view differences and zero differences in the selected world checkpoints. Own command queues and resources are included in the comparison.

The player-run audit confirms that the inserted startup STOP was blocked at frame 59. The fixture applies the same rule in both modes. This establishes comparison under the explicit artificial startup control. [Verified evidence](../evidence/data-03/matched_startup_v3_verified.json) records the full comparison, command logs and bounded interpretation.

The controlled engine/API experiment is complete for this fixture. Remaining review covers the human/UI boundary, conservative typed-radar and contact-memory policies, the queue cap of 16, and consumer acceptance of the candidate schema. Actual downstream normalization/history integration needs validation when those consumers exist. Schema-v1 approval remains false until the shared decisions are recorded.
