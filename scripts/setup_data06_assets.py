#!/usr/bin/env python3
"""Populate the pinned game and map cache for a prepared DATA-06 job manifest."""
import argparse
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

from run_data01 import sha256
from run_data05_match import ROOT, require
from run_data06 import load_jobs


def prepare(jobs_path, engine, assets, reports):
    jobs, versions = load_jobs(jobs_path)
    reports.mkdir(parents=True, exist_ok=True)
    for kind in ('maps', 'packages', 'pool'):
        (assets / kind).mkdir(parents=True, exist_ok=True)
    active = {r['game_version'].removeprefix('Beyond All Reason ') for r in jobs}
    for version in sorted(active):
        pin = versions[version]
        package = assets / 'packages' / pin['rapid_package']
        if not package.exists():
            with tempfile.TemporaryDirectory(dir=package.parent) as temporary:
                fetched = Path(temporary) / package.name
                with urllib.request.urlopen(
                    f'https://repos.beyondallreason.dev/byar/packages/{package.name}', timeout=60
                ) as response, fetched.open('wb') as output:
                    output.write(response.read())
                require(sha256(fetched) == pin['rapid_package_sha256'], 'Rapid package download hash mismatch')
                fetched.replace(package)
        require(sha256(package) == pin['rapid_package_sha256'], 'Cached Rapid package hash mismatch')
        subprocess.run([sys.executable, ROOT / 'scripts/verify_pool.py', package, assets / 'pool',
                        '--output', reports / f'{version}-pool.json', '--fetch-missing'], check=True)

    env = dict(os.environ, PRD_HTTP_SEARCH_URL='https://files-cdn.beyondallreason.dev/find')
    maps = {row['map_file']: row['map_name'] for row in jobs}
    for filename, name in sorted(maps.items()):
        cached = [p for p in (assets / 'maps').iterdir()
                  if p.stem.lower() == filename.lower() and p.suffix in ('.sd7', '.sdz')]
        if not cached:
            subprocess.run([engine / 'pr-downloader', '--filesystem-writepath', assets,
                            '--download-map', name], check=True, env=env, timeout=1200)
            cached = [p for p in (assets / 'maps').iterdir()
                      if p.stem.lower() == filename.lower() and p.suffix in ('.sd7', '.sdz')]
        require(len(cached) == 1, f'Expected exactly one map file: {filename}')
        print(f'{filename} {sha256(cached[0])}', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', type=Path, required=True)
    parser.add_argument('--engine', type=Path, default=ROOT / 'runtime/engine')
    parser.add_argument('--assets', type=Path, default=ROOT / 'runtime/data')
    parser.add_argument('--reports', type=Path, default=ROOT / 'output/person-3/setup')
    args = parser.parse_args()
    prepare(args.jobs, args.engine.resolve(), args.assets.resolve(), args.reports.resolve())


if __name__ == '__main__':
    main()
