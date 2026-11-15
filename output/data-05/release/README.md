# DATA-05 validated-match checkpoints

This directory contains complete, validated match files as they are committed and pushed. The full 20-match release is still in progress until `index.json` and the final acceptance report are present. The original selection and split assignments remain frozen in `evidence/data-05/v0_matches.csv` and `split_manifest.csv`.

## Retrieve a completed match

From a `team-a` checkout, use the replay ID of a committed manifest:

```bash
git pull --ff-only origin team-a
python3 scripts/restore_data05.py --match e28fb16a778090a7dc7fa6dbe4949483
```

The files are restored under `output/data-05/restored/<replay_id>/`. Python 3.10+ and its standard library are sufficient; Git LFS is not used. Restoration verifies each compressed part and each exact original file's size and SHA-256. Existing changed files are never overwritten.

## Included data

Each manifest records 20 original files: the source replay, 30 Hz observations, decoded order packets and commands, F-1 state/command pairs, ordered action groups, every-command outcomes, diagnostic callbacks, player/team mapping, source/input provenance, measurements, coverage validation and independent raw-file audits. Original identifying startscripts and engine logs are separate from these routine reports. The source replay preserves its original public archive contents.

`parts/` contains content-addressed XZ archives. Each part represents at most 64 MiB of original bytes and is below GitHub's file limit. `manifests/<replay_id>.json` lists the exact ordered parts, their checksums and the original file checksums. Concatenating their decompressed bytes recreates the original file; the restore script performs this safely.

Use only one copy of each replay ID. Both player perspectives and every history window retain that match's frozen split. DATA-01 is explicitly a training match because it was already used for development.

These captures retain the legacy DATA-01 observation subset: allied/current-LOS units, own resources and capped own queues. Radar/memory and the unfinished DATA-03 player-property certification are separate work. Privileged diagnostics are not policy input features, and original requested orders are not proof of engine execution.

## Completion checks

After all 20 matches pass, the pipeline produces `index.json`, train-only normalization/action-frequency statistics, a per-replay processing-stage ledger, actual-frame history metadata and corpus phase/composition reports. The final acceptance check restores the data, independently checks raw coverage and source pairs/groups, reproduces the training-only fit, and verifies the published GitHub files. See [the plan](../../../docs/data-05/completion-plan.md) and [resource controls](../../../docs/data-05/resource-controls.md).
