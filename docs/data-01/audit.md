# Final audit against GitHub issue #1

Audit date: November 5, 2026. The live [DATA-01 issue](https://github.com/Na00s/hpml/issues/1) was open during this audit and was subsequently closed with user approval. All requested technical deliverables were present locally and verified. Three handoff/documentation gaps were corrected during this audit; the measured captures and performance values did not change. On November 13, the saved data deliverables were prepared for publication as lossless gzip files in Git; see the [download guide](../../output/data-01/README.md).

## Requirement-to-evidence check

| Issue requirement | Finding | Evidence |
|---|---|---|
| Start with pinned reproduction and three included examples | First-minute counts reproduce; all three complete example pairs match exactly | `evidence/data-01/baseline-comparison.json` |
| Reconstruct a complete match | Two separate engine runs cover frames 0–21,642, including both players and Gaia separately | Per-run `validation.json`; `final-audit.json` |
| Run decoder, exporter and joiner separately | Separate commands, logs, exit status and GNU time measurements for each stage | Per-run `metrics.json`, retained original stage files |
| Record replay, engine, game and map versions/checksums | Input hashes agree with frozen provenance; all 18,518 pool entries verified; local/replay map/game checksums match | `inputs.json`, per-run manifests and engine audits |
| Separate output directories | Baseline, full-a and full-b use distinct data/config/log/output paths | Per-run manifests and command arguments |
| Expected/observed frames per player, gaps and duplicates | 21,643 frames per human player; zero gaps/duplicates; raw sets independently recomputed | Per-run validation and `final-audit.json` |
| Define first/last frames and termination | Frame 0 inclusive; computed GameOver at 21,637; chosen recorded endpoint 21,642; trailing frames through 21,788 excluded explicitly | Results boundary discussion; original decoder and callback records |
| Five annotated gameplay transitions | Construction, group movement, combat, death and LOS entry/exit; original packets, issuing-player F-1 input and subsequent observations included | `transitions.md`, five JSON excerpts and index |
| Measure wall/CPU time, peak host memory and output bytes by stage | Both runs have every requested measurement; recomputed file sizes and original stage files agree with report inputs | Per-run metrics; `final-audit.json` |
| Reproducible command sequence | Self-contained asset setup, hash/pool validation, baseline/full captures, comparison and packaging commands | `reproduce.md`; six Bash blocks pass syntax checking |
| Complete-match summary | Coverage, player counts, grouping, terminal semantics, stage costs and limits documented | `results.md` |
| Account for unexplained mismatches | Observed timing and height offsets explicitly distinguished from proven causes; lifecycle and callback-count differences explained within evidence limits | Results discrepancy list and transition annotations |
| Equivalent canonical records on rerun | 64,929 states, 2,802 pairs, 534 groups and 2,802 commands match exactly; their raw SHA-256 values also match | `repeat-comparison.json`, raw artifact manifests |
| Running implementation record (user request) | Methods, source inspection, failures, corrections, scene selection, measurements and final audit recorded | `work-log.md` |

Evidence filenames above are relative to `evidence/data-01` unless a document is named.

## Independent checks performed

Ran `scripts/audit_data01_deliverables.py` over the saved baseline and both full runs. It rehashed all **42 indexed artifacts**, recomputed raw frame sets, and checked **5,640 saved pairs** against original commands and exact raw F-1 observations. It also reconstructed command conservation from **1,087 player/frame groups**, verified callback/completion accounting and original game-over records, and reconciled metrics with original stage measurement files and current output byte counts.

The auditor checks all five transition excerpts against their source rows, original packet/command records, phase/resources/unit fields, issuing-player F-1 views and privileged-view labels. Destruction audit events must exist in the original audit stream. It does not establish correctness merely by reading a saved `valid: true` flag.

Additionally reran the packet decoder from the pinned replay into a new audit directory: decoded packet and command files match the measured originals exactly. All 17 automated tests pass; Python compilation and `git diff --check` pass. Local document links exist and all six reproduction Bash blocks parse.

Machine-readable audit: [final-audit.json](../../evidence/data-01/final-audit.json).

## Corrections made during this audit

1. Replaced an indirect setup reference with a self-contained sequence. Previously, the referenced guide downloaded the replay to `runtime/data/demos`, while the full-match commands expected `runtime/assets`. The revised guide uses consistent paths and executes all four pinned input hash checks explicitly.
2. Added the owner's actual frame-5576 request and team-1 frame-5575 input to the LOS example as privileged context. The example originally had no contextual order. `paired_view_team` now distinguishes the issuing player's view from the observing team, so no owner information is silently presented as team 0's input.
3. Qualified causal explanations. The five-frame GameOver callback/packet offset is measured and does not represent missing frames, but its exact upstream cause was not traced. Likewise, the construction-height difference is measured without asserting an unverified terrain mechanism. Source hashes identify source versions; they do not recreate missing source files by themselves.

## Completion boundary and remaining review

The technical deliverables requested by issue #1 are complete for this pinned match. The exact causes of the reported timing and placement-height offsets remain documented investigations; they are not silently treated as resolved. Comprehensive state/visibility coverage and archive compatibility remain later issues.

Both full captures were automated on this host. An independent human or second-machine reproduction has not occurred and is not claimed; issue #1 asks for rerunnable equivalent records, which the independent captures demonstrate on this host. The broader repository's teammate-review convention remains a review step.

The user approved committing and pushing `team-a`, closing issue #1, and linking the implementation commit on November 5, 2026. This approval supersedes the earlier publication/closure hold. Raw captures remain in ignored local storage with hashes and reproduction instructions; the repository contains compact evidence. The issue comment records the published commit. No independent human or second-machine reproduction is implied by this approval.
