# DATA-01 published captures

These are the original saved outputs from issue #1, produced with implementation commit `8d6792b`. They retain the measured bytes and checksums; publication does not rerun the engine or change the historical observation format.

## Download

Run from your checkout:

```bash
git switch team-a
git pull --ff-only origin team-a
(cd output/data-01 && sha256sum -c SHA256SUMS)
python3 scripts/restore_data01.py
(cd output/data-01 && sha256sum -c JSONL_SHA256SUMS)
```

Use branch `team-a` when cloning a new checkout:

```bash
git clone --branch team-a https://github.com/Na00s/hpml.git
cd hpml
(cd output/data-01 && sha256sum -c SHA256SUMS)
python3 scripts/restore_data01.py
(cd output/data-01 && sha256sum -c JSONL_SHA256SUMS)
```

The complete JSONL contents are stored as `.jsonl.gz` files in ordinary Git on GitHub. No Git LFS access is required: the repository's LFS budget rejected the initial upload, so these deliverables use lossless compression instead. The restore script uses Python's standard library, checks each original size and SHA-256 before publishing a restored file, and verifies existing files without overwriting them. To restore only the requested full capture, run `python3 scripts/restore_data01.py --run full-a`.

## Files to use

Start with [full-a/data/bar_state_frames.jsonl.gz](full-a/data/bar_state_frames.jsonl.gz), the compressed full-match observation file. Restoration creates the original 1,095,904,500-byte `output/data-01/full-a/data/bar_state_frames.jsonl`. The directory is `full-a`, and the restored extension is `.jsonl`.

The table lists restored JSONL paths; their committed archives append `.gz`. Small JSON reports are committed directly.

| Path inside each run | Contents |
|---|---|
| `data/bar_state_frames.jsonl` | 30 Hz team observations, including Gaia as a separate perspective |
| `decoded/command_packets.jsonl` | Original decoded order packets and batch grouping |
| `decoded/commands.jsonl` | Expanded original requested commands |
| `decoded/summary.json` | Decoder counts, endpoint and supported-command limitations |
| `paired/state_command_pairs.jsonl` | Each supported command paired with its issuing team's F-1 state |
| `paired/state_action_groups.jsonl` | Commands grouped by player/frame, retaining packet order |
| `paired/command_outcomes.jsonl` | Outcome for every decoded command, including excluded commands |
| `paired/pairing_summary.json` | Join counts and alignment rules |
| `data/bar_state_command_widget.jsonl` | Privileged diagnostic callbacks and completion records; separate from policy inputs |
| `manifest.json`, `artifacts.json` | Original source/input provenance and artifact hashes |
| `metrics.json`, `*-metrics.json` | Reported measurements and original per-stage measurements |
| `validation.json`, `engine-audit.json` | Coverage validation and sanitized compatibility findings |

[baseline](baseline) contains frames 0–1800; [full-a](full-a) and [full-b](full-b) contain the two complete captures, frames 0–21,642. Each full capture has 2,802 paired command records and 534 action groups. Use one complete capture for training; the other establishes repeatability and is not an additional match or held-out split.

The name-free [player/team mapping](../../examples/player_teams.txt) is sufficient for the joiner and validator. The map is Great Divide V1, the game is BAR `test-31368-8379d65`, and the engine is Recoil 2026.07.04. The replay ID and asset hashes are in each manifest.

## Validate and load

Run these commands from the repository root. They use the existing capture and write only to a new output location:

```bash
python3 scripts/validate_match.py \
  --states output/data-01/full-a/data/bar_state_frames.jsonl \
  --diagnostics output/data-01/full-a/data/bar_state_command_widget.jsonl \
  --decoded output/data-01/full-a/decoded/summary.json \
  --startscript examples/player_teams.txt \
  --paired output/data-01/full-a/paired/pairing_summary.json \
  --out /tmp/data01-downloaded-validation.json

python3 scripts/join_state_commands.py \
  --states output/data-01/full-a/data/bar_state_frames.jsonl \
  --commands output/data-01/full-a/decoded/commands.jsonl \
  --startscript examples/player_teams.txt --end-frame 21642 \
  --out output/data-01-rejoined
```

For the short baseline validator, add `--expected-end 1800`. Read JSONL one line at a time rather than loading the 1.1 GB observation file into one JSON object. The [results](../../docs/data-01/results.md), [transition annotations](../../docs/data-01/transitions.md) and [semantics](../../docs/semantics.md) explain the schema and causal alignment.

## Scope and provenance

These are the legacy DATA-01 observations: current LOS and allied units, with no radar-only contacts or remembered enemies. Enemy-property visibility was not certified by issue #1. The later DATA-03 restricted-view adapter is a separate derivative and is not substituted here. Terminal context and delayed removal of dying units retain the documented limitations.

`SHA256SUMS` covers the compressed archives and small reports; `JSONL_SHA256SUMS` covers the exact restored JSONL files. Their original manifests also list `data/infolog.txt`, which remains local along with the identifying startscript, engine logs, caches and external assets. Those files are not required to load the published observations or commands. The historical full audit requires those original local inputs; its saved result is in [evidence/data-01/final-audit.json](../../evidence/data-01/final-audit.json).

Historical stage byte totals count the original capture outputs; the later gzip distribution copies are excluded from that recomputation. The original measurements have not been replaced by compression or download timings.
