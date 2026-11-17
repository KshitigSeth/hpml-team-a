#!/usr/bin/env python3
"""Restore byte-exact DATA-05 files from committed, checksummed XZ parts."""
import argparse
import hashlib
import json
import lzma
import os
from pathlib import Path
import tempfile
from run_data01 import sha256

ROOT = Path(__file__).resolve().parents[1]


def safe_path(root, relative):
    path = Path(relative)
    if path.is_absolute() or '..' in path.parts:
        raise ValueError(f'Unsafe archive path: {relative}')
    result = root / path
    if not result.resolve().is_relative_to(root.resolve()):
        raise ValueError(f'Archive path escapes destination: {relative}')
    return result


def restore_file(release, target, record):
    if target.exists():
        if target.stat().st_size != record['bytes'] or sha256(target) != record['sha256']:
            raise ValueError(f'Existing file differs; refusing overwrite: {target}')
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    digest, size = hashlib.sha256(), 0
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix='.data05-', delete=False) as output:
            temporary = Path(output.name)
            for part in record['parts']:
                source = safe_path(release, part['path'])
                if source.stat().st_size != part['bytes'] or sha256(source) != part['sha256']:
                    raise ValueError(f'Corrupt/missing compressed part: {source}')
                raw_digest, raw_size = hashlib.sha256(), 0
                with lzma.open(source, 'rb') as stream:
                    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                        raw_digest.update(chunk)
                        digest.update(chunk)
                        raw_size += len(chunk)
                        size += len(chunk)
                        output.write(chunk)
                if raw_size != part['raw_bytes'] or raw_digest.hexdigest() != part['raw_sha256']:
                    raise ValueError(f'Corrupt decompressed part: {source}')
        if size != record['bytes'] or digest.hexdigest() != record['sha256']:
            raise ValueError(f'Restored original hash/size mismatch: {target}')
        os.link(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def restore_match(release, destination, manifest):
    if manifest['format'] not in ('data05-xz-parts-v1', 'data05-native-xz-parts-v1') or not manifest['complete']:
        raise ValueError('Unsupported or incomplete match publication')
    root = safe_path(destination, manifest['replay_id'])
    for name, record in manifest['files'].items():
        restore_file(release, safe_path(root, name), record)
    print(f'Verified and restored {manifest["replay_id"]}: {len(manifest["files"])} files', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--match', dest='replay_id')
    parser.add_argument('--release', type=Path, default=ROOT / 'output/data-05/release')
    parser.add_argument('--out', type=Path, default=ROOT / 'output/data-05/restored')
    args = parser.parse_args()
    index_path = args.release / 'index.json'
    if not index_path.exists() and args.replay_id:
        path = safe_path(args.release, 'manifests/' + args.replay_id + '.json')
        manifest = json.loads(path.read_text())
        if manifest['replay_id'] != args.replay_id:
            raise ValueError('Checkpoint manifest identity mismatch')
        restore_match(args.release, args.out, manifest)
        return
    index = json.loads(index_path.read_text())
    entries = [entry for entry in index['matches'] if args.replay_id is None or entry['replay_id'] == args.replay_id]
    if not entries:
        raise ValueError('Match is not in the published release')
    for entry in entries:
        path = safe_path(args.release, entry['manifest'])
        if sha256(path) != entry['sha256']:
            raise ValueError('Publication manifest hash mismatch')
        manifest = json.loads(path.read_text())
        if (entry['replay_id'], entry['split']) != (manifest['replay_id'], manifest['split']):
            raise ValueError('Index/match split mismatch')
        restore_match(args.release, args.out, manifest)


if __name__ == '__main__':
    main()
