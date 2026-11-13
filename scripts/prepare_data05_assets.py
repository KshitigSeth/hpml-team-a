#!/usr/bin/env python3
"""Resolve the frozen first-20 maps and record pinned engine/game asset hashes."""
import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import time
from run_data01 import sha256
from run_data05_match import ROOT, require, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', type=Path, default=ROOT / 'runtime/engine')
    parser.add_argument('--assets', type=Path, default=ROOT / 'runtime/data')
    parser.add_argument('--search-url', default='https://files-cdn.beyondallreason.dev/find',
                        help='BAR map resolver; the generic Spring resolver lacks some selected maps.')
    args = parser.parse_args()
    engine, assets = args.engine.resolve(), args.assets.resolve()
    log_root = ROOT / 'output/data-05/asset-downloads'
    log_root.mkdir(parents=True, exist_ok=True)
    evidence = ROOT / 'evidence/data-05/completion'
    evidence.mkdir(parents=True, exist_ok=True)
    pins = json.loads((ROOT / 'evidence/provenance.json').read_text())
    package = assets / 'packages/94e5ffea31d0f07f69e196472aeba83a.sdp'
    require(sha256(package) == pins['files']['game_package.sdp']['sha256'], 'game pin mismatch')
    result = {'engine': subprocess.check_output([str(engine / 'spring-headless'), '--sync-version'], text=True).strip(),
              'engine_executable_sha256': sha256(engine / 'spring-headless'),
              'game_package_sha256': sha256(package), 'maps': [],
              'runtime_compatibility': 'Established separately by each replay engine audit, not by asset presence.'}
    require(result['engine'] == pins['engineVersion'], 'engine version mismatch')
    rows = list(csv.DictReader((ROOT / 'evidence/data-05/v0_matches.csv').open()))
    maps = {row['map_file']: row['map_name'] for row in rows}
    for basename, map_name in sorted(maps.items()):
        started = time.monotonic()
        record = {'map_file': basename, 'map_name': map_name, 'search_url': args.search_url}
        try:
            found = [p for p in (assets / 'maps').iterdir() if p.suffix in ('.sd7', '.sdz') and p.stem.lower() == basename.lower()]
            if not found:
                command = [str(engine / 'pr-downloader'), '--filesystem-writepath', str(assets), '--download-map', map_name]
                download_env = os.environ.copy()
                download_env['PRD_HTTP_SEARCH_URL'] = args.search_url
                with (log_root / (basename + '.log')).open('w') as log:
                    subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, env=download_env, check=True, timeout=1200)
                found = [p for p in (assets / 'maps').iterdir() if p.suffix in ('.sd7', '.sdz') and p.stem.lower() == basename.lower()]
            require(len(found) == 1, f'expected one resolved archive for {basename}')
            record.update(status='asset_verified', archive_name=found[0].name, bytes=found[0].stat().st_size, sha256=sha256(found[0]))
        except Exception as error:
            record.update(status='failed', error=f'{type(error).__name__}: {error}')
        record['wall_seconds'] = time.monotonic() - started
        result['maps'].append(record)
        save(evidence / 'assets.json', result)
        print(json.dumps(record), flush=True)
    subprocess.run([__import__('sys').executable, str(ROOT / 'scripts/verify_pool.py'), str(package), str(assets / 'pool'), '--output', str(evidence / 'pool-validation.json')], check=True)
    require(all(record['status'] == 'asset_verified' for record in result['maps']), 'some maps failed; inspect assets.json')


if __name__ == '__main__':
    main()
