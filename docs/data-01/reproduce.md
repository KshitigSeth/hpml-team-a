# Reproduce DATA-01

To download the existing validated captures without running the engine, follow [the download, restore and checksum instructions](../../output/data-01/README.md). The commands below recreate the historical measurements and require fresh output paths; the saved run directories are now versioned deliverables.

Use Linux x86-64 with Python 3.10+, Bash, curl, GNU time, `timeout` and a BCJ2-capable 7-Zip. Run from the repository root. Asset setup is separate from measured decoding, playback and joining.

## Obtain and verify the pinned inputs

The following setup uses the same paths as the capture commands below. Use a fresh checkout, or reuse already verified assets. 7-Zip is installed locally; no system package installation is required.

```bash
mkdir -p runtime/7zip runtime/assets runtime/engine runtime/data/maps
curl -fL https://www.7-zip.org/a/7z2501-linux-x64.tar.xz -o runtime/assets/7zip.tar.xz
tar -xf runtime/assets/7zip.tar.xz -C runtime/7zip

curl -fL 'https://github.com/beyond-all-reason/RecoilEngine/releases/download/2026.07.04/recoil_2026.07.04_amd64-linux.7z' \
  -o runtime/assets/engine.7z
runtime/7zip/7zz x runtime/assets/engine.7z -oruntime/engine -y

curl -fL 'https://zero-k.info/content/games/great_divide_v1.sd7' \
  -o runtime/data/maps/great_divide_v1.sd7
curl -fL 'https://storage.uk.cloud.ovh.net/v1/AUTH_10286efc0d334efd917d476d7183232e/BAR/demos/2026-09-21_22-59-30-616_Great%20Divide%20V1_2026.07.04.sdfz' \
  -o runtime/assets/bar_sample.sdfz

env PRD_RAPID_USE_STREAMER=false \
  PRD_RAPID_REPO_MASTER=https://repos.beyondallreason.dev/repos.gz \
  runtime/engine/pr-downloader --filesystem-writepath "$PWD/runtime/data" \
  --download-game 'Beyond All Reason test-31368-8379d65'

python3 - <<'PYVERIFY'
import hashlib
import json
from pathlib import Path
pins = json.loads(Path('evidence/provenance.json').read_text())['files']
files = {
    'engine.7z': 'runtime/assets/engine.7z',
    'great_divide_v1.sd7': 'runtime/data/maps/great_divide_v1.sd7',
    'bar_sample.sdfz': 'runtime/assets/bar_sample.sdfz',
    'game_package.sdp': 'runtime/data/packages/94e5ffea31d0f07f69e196472aeba83a.sdp',
}
for name, filename in files.items():
    actual = hashlib.sha256(Path(filename).read_bytes()).hexdigest()
    if actual != pins[name]['sha256']:
        raise SystemExit(f'Input hash mismatch: {filename}')
    print(f'Verified {name}: {actual}')
PYVERIFY

python3 scripts/verify_pool.py \
  runtime/data/packages/94e5ffea31d0f07f69e196472aeba83a.sdp \
  runtime/data/pool --output runtime/pool_validation.json
```

The shared `runtime/data` holds asset inputs only. The driver installs the exporter and creates settings in each new capture directory. Public replay metadata and historical background are in [the original reproduction guide](../reproduce.md).

The check must exit successfully with zero failures. To repair a reported digest, download its gzip from `https://repos.beyondallreason.dev/byar/pool/<first-two-hex>/<remaining-hex>.gz`, replacing only that pooled file, then rerun validation. Keep the failing and repaired reports.

## Baseline and full captures

Run the fast checks:

```bash
python3 -m unittest discover -s tests -v
python3 scripts/join_state_commands.py \
  --states examples/state_frames.jsonl --commands examples/commands.jsonl \
  --startscript examples/player_teams.txt --out output/data-01/example
```

Each run directory must be new. The driver refuses an existing directory, pins replay/map/package hashes, creates an isolated engine configuration and links shared read-only asset inputs. Never run two captures with the same engine data directory.

```bash
python3 scripts/run_data01.py --engine runtime/engine --assets runtime/data \
  --replay runtime/assets/bar_sample.sdfz --out output/data-01/baseline --short

python3 scripts/run_data01.py --engine runtime/engine --assets runtime/data \
  --replay runtime/assets/bar_sample.sdfz --out output/data-01/full-a

python3 scripts/run_data01.py --engine runtime/engine --assets runtime/data \
  --replay runtime/assets/bar_sample.sdfz --out output/data-01/full-b
```

Default requested playback speed is 20 and the per-stage watchdog is 1,800 wall seconds. The manifest stores actual settings. Short mode captures frames 0–1800 inclusive. Full mode derives the endpoint from the first recorded GAMEOVER frame, requires the independently computed GameOver callback, and samples through the intended endpoint. The engine ignores recorded GAMEOVER packets, so callback and packet frames are reported separately. Each observation is the GameFrame callback before that frame's main simulation update; there is no synthetic post-terminal state. Orders at F use F-1.

The driver runs and times these existing stages separately:

1. `parse_bar_demo.py`: replay → decoded packets, orders and startscript.
2. `run_replay.sh`: exact engine playback → team observations and separate privileged audit diagnostics.
3. `join_state_commands.py`: observations + orders → pairs, ordered player/frame groups and every-command outcome records.

It then runs `validate_match.py` against independent replay bounds and writes `validation.json`. Check engine checksums and errors using the report-generation instructions/results alongside this guide; state coverage alone is not proof of compatible simulation.

## Compare and inspect

```bash
python3 scripts/compare_captures.py \
  output/data-01/full-a/data/bar_state_frames.jsonl \
  output/data-01/full-b/data/bar_state_frames.jsonl \
  --out output/data-01/state-comparison.json

python3 scripts/compare_captures.py \
  output/data-01/full-a/paired/state_command_pairs.jsonl \
  output/data-01/full-b/paired/state_command_pairs.jsonl \
  --out output/data-01/pair-comparison.json

python3 scripts/inspect_transitions.py output/data-01/full-a \
  --out output/data-01/transitions
```

Canonical comparison retains exact numbers, queues and command order. It normalizes object keys and unit-set enumeration by ID. Any difference fails the comparison and must be inspected, not silently rounded away.

The transition selector emits focused state excerpts for construction, group movement, combat, death and visibility. It includes original requests and F-1 evidence when relevant. Owner-view records and UnitDestroyed callbacks are explicitly privileged audit evidence. Read the annotations before interpreting an earlier order as a cause.

## Inspectable artifacts

Each run contains `manifest.json`, `metrics.json`, `artifacts.json`, `validation.json`, stage stdout/stderr logs, decoded originals, raw capture/audit files, `paired/pairing_summary.json`, pairs/groups and `paired/command_outcomes.jsonl`. The manifest records source-file hashes to identify and verify the implementation used; retain the reviewed source alongside those fingerprints when sharing a run; the artifact index records byte sizes and SHA-256 for large outputs.

Observations, original decoded commands, joined records, diagnostic JSONL and stage measurements are versioned under `output/data-01`; JSONL files use lossless gzip compression in ordinary Git. Original player-identifying startscripts, engine logs, settings, caches and external assets remain ignored. Use `examples/player_teams.txt` for this match's player/team mapping without the original identifying startscript. The committed sanitized engine audits retain compatibility findings. This repository does not bundle external engine/game assets.

A second automated run is a repeatability check on this machine. A teammate reproduction is a separate review activity and must not be claimed unless it actually happened.

After both runs pass, package the compact evidence and run all comparisons and transition selection with:

```bash
python3 scripts/package_data01.py output/data-01/full-a output/data-01/full-b \
  --baseline output/data-01/baseline --out evidence/data-01
```

This copies numeric manifests, measurements, coverage reports and sanitized engine audits, compares states/pairs/groups/commands exactly, and generates five focused transition files. It fails if either capture is invalid or the repeat differs. The running log and narrative results remain human-reviewed explanations of those machine-readable artifacts.


## Audit existing deliverables without replaying the game

```bash
python3 scripts/audit_data01_deliverables.py --runs output/data-01 \
  --out evidence/data-01/final-audit.json
```

This rehashes saved artifacts, checks raw frame sets, compares every pair and group with source commands and exact F-1 observations, and reconciles metrics with original measurement files. It does not substitute a new engine run or new performance measurement.

This historical audit requires the complete local run, including original engine logs and startscripts. For a fresh checkout, use the published checksums, restore script and capture-validation commands in the download guide instead. The immutable original artifact manifests include both published data and those local-only audit inputs.
