# DATA-01 deliverables

Issue: [#1 — reconstruct one complete match](https://github.com/Na00s/hpml/issues/1). Work branch: `team-a`. The user approved publication and issue closure on November 5, 2026. See the linked issue for its current state.

- [Final issue audit](audit.md): requirement matrix, raw-file verification, corrections and review boundary.
- [Results and limitations](results.md): coverage, terminal semantics, measured stage costs and remaining review.
- [Implementation plan](../data-01-plan.md): scope, order of work and completion criteria.
- [Reproduction guide](reproduce.md): asset verification, isolated runs, measurements, validation and comparison commands.
- [Five annotated transitions](transitions.md): original requests, earlier inputs, outcomes and interpretation limits.
- [Running work log](work-log.md): methods, source findings, failures, corrections and measured observations.

Full observations, original decoded packets, joined records, diagnostic JSONL and stage measurements are versioned under [output/data-01](../../output/data-01/README.md). JSONL files are stored losslessly compressed in ordinary Git; the restore command recreates their exact original paths and checksums. Follow the linked download instructions to retrieve the deliverables without replaying the game. Compact numeric evidence remains under `evidence/data-01`; engine assets, original player-identifying startscripts and engine logs remain local.
