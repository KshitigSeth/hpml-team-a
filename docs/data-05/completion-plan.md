# DATA-05 completion plan

Source: [issue #5](https://github.com/Na00s/hpml/issues/5), read November 13, 2026. This plan is recorded before implementation. Work is on `team-a`; the frozen November 12 census, split and first-20 manifests remain immutable historical inputs.

## Ordered execution

1. **Freeze inputs and acceptance criteria.** Record source commit, issue requirements and hashes of the existing census, download, split and first-20 manifests. Reproduce the split and confirm both views/history windows retain their match's assignment. Keep DATA-01 in training as already documented.
2. **Verify downloads and compatible assets.** Retrieve candidates from the recorded URLs, verify compressed/content hashes and engine game IDs, and retain duplicate checks. Resolve the selected 20 maps and pinned game/engine. Record engine, game and map compatibility independently from download, playback, extraction and validation. Use explicit `not_attempted`, success and failure states with reasons; never infer runtime compatibility from metadata alone.
3. **Validate 20 complete matches.** Reuse the published, audited DATA-01 capture with explicit provenance. For the other 19, use isolated engine directories and the existing 30 Hz/F-1 extraction semantics, independently decoded endpoints, engine checksum/desync checks, raw per-player frame coverage, completion events and original command accounting. Audit saved pairs/groups against source commands and earlier states. Begin with one new match, then use bounded concurrency within host memory. Retain failures; diagnose them before retrying. If an originally selected match proves incompatible, keep its rejection and selection history immutable and record any deterministic replacement and its unchanged whole-match split explicitly. Do not silently substitute successful games.
4. **Fit train-only statistics.** Define the exact numeric feature set, missing/hidden handling, eligible preterminal observations and phase boundaries. Fit normalization and action frequencies only on the validated training subset; record included match IDs, source hashes, counts and formulas. Count original order packets separately from expanded command rows. Validation/test inputs must not change fitted statistics.
5. **Complete corpus and bias report.** Describe map, faction, length, version, skill and phase composition. Report the full filtering/stage funnel, failed or excluded matches, and whether filtering/extraction changes that composition. Explain repeat-player overlap, narrow date/version coverage and limits of the test distribution. Separate candidate pool counts from validated release counts. A harder generalization split is optional in the issue and is not required for closure.
6. **Run acceptance checks.** Test stage accounting and failure paths, duplicate handling, immutable split reproduction, real match/window boundaries, train-only fitting, and archive restoration. Run the combined existing suite, compile/syntax checks, independent release audit and a fresh-download verification. Keep local mock tests distinct from live engine evidence; completion of DATA-05 does not certify DATA-03's unfinished player-visibility contract.
7. **Publish and reconcile.** Commit and push the required replay/state/action release, stage manifests, train-only statistics, corpus report, hashes and reproduction commands to GitHub. Use lossless compression and bounded-size archive parts if necessary; restore must reproduce exact source bytes. Keep player identities out of routine reports and identifying startscript/log inputs separate. Close the requirement matrix only after remote retrieval and verification succeed; report any actual remaining gap plainly.

## Requirement-to-acceptance matrix

| Issue requirement | Acceptance evidence |
|---|---|
| Candidate replay manifest and reproducible filtering | Frozen census hash, per-replay metadata/rejection reason, runnable filter |
| Separate download/engine/game/map/playback/extraction/validation stages | Versioned per-replay stage ledger with evidence paths, explicit unattempted states and failures |
| Replay identifier/content deduplication and alternate-ID investigation | Verified download hashes, decompressed hashes, engine game IDs and duplicate report |
| Immutable whole-match split before history construction | Existing split unchanged; deterministic reconstruction; both views/windows tied to replay ID |
| Train-only normalization and action-frequency statistics | Declared feature/statistics contract, training match/source manifest, leakage tests and saved statistics |
| Corpus composition including phase and skill | Candidate-versus-release tables and phase counts from actual extracted records |
| Filtering/extraction bias and supported test claims | Measured funnel/composition comparison and documented scope limits |
| Representative 20 validated matches before expansion | Twenty complete run records with validated raw frame coverage, compatibility, joins and full published data |
| History cannot cross match/split boundaries | Tests plus checks on the actual release metadata and frame ranges |
| Required deliverables available to teammates | GitHub commit, lossless archived contents, checksums, restore/loading/reproduction commands and remote verification |

## Progress record

- Plan recorded; no additional match is claimed extracted or validated at this stage.
- Resource protocol amended after the user reported WSL/VSCode disconnections: one capture worker only; engine, validation, analysis and compression run serially. The raw audit uses a byte-offset index and one decoded snapshot rather than retaining all predecessor payloads. Remaining work runs in a temporary user service with an 8 GiB memory cap, zero swap, 150% CPU quota, niceness 10 and idle I/O priority. These limits were checked against the actual kernel cgroup files. No global WSL settings are changed. Preserve interrupted attempts, and stop on failure rather than launching more heavy work automatically.
