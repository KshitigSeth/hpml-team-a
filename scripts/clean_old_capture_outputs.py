#!/usr/bin/env python3
"""Delete only authorized generated captures, preserving tracked publications/assets."""
import fcntl
import json
import os
from pathlib import Path
import subprocess

from run_data05_match import ROOT, require, save

CAPTURE_ROOTS = (
    'output/data-05/runs', 'output/data-05/interrupted', 'output/data-05/release',
    'output/data-01/full-a', 'output/data-01/full-b', 'output/data-01/baseline',
    'output/capture-native', 'output/capture-benchmark',
    'runtime/capture-benchmark-restored-v3', 'runtime/native-verify-v2/runtime',
    'runtime/verify-capture-v3/runtime',
)


def delete_generated(directory, tracked):
    result = {'files_deleted':0,'logical_bytes_deleted':0,'tracked_files_preserved':0}
    require(not directory.is_symlink(), 'Cleanup root must not be a symlink')
    if not directory.exists():return result
    for base, dirs, files in os.walk(directory,topdown=False,followlinks=False):
        parent = Path(base)
        for name in files+dirs:
            p = parent/name
            if p.relative_to(ROOT).as_posix() in tracked:
                result['tracked_files_preserved'] += 1;continue
            if p.is_symlink() or p.is_file():
                result['logical_bytes_deleted'] += p.lstat().st_size
                p.unlink();result['files_deleted'] += 1
            elif p.is_dir():
                try:p.rmdir()
                except OSError:pass  # A tracked published artifact remains inside.
    try:directory.rmdir()
    except OSError:pass
    return result


def main():
    out = ROOT/'evidence/data-05/native-v1/cleanup.json'
    require(not out.exists(),'Cleanup records are immutable')
    active = list(Path('/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice').glob('hpml-*.service/cgroup.events'))
    require(not any('populated 1' in p.read_text() for p in active),'A capture/verification service is still active')
    lock = (ROOT/'output/data-05/capture.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    tracked = set(subprocess.check_output(['git','ls-files','-z'],cwd=ROOT,text=True).split('\0'))
    old_statuses = []
    for base in ('output/data-05/runs','output/data-05/interrupted'):
        for p in (ROOT/base).glob('*/status.json'):
            old_statuses.append({'path':p.relative_to(ROOT).as_posix(),'status':json.loads(p.read_text())})
    out.parent.mkdir(parents=True,exist_ok=True)
    result = {'authorization':'User requested old generated captures be deleted and all twenty recaptured from scratch.',
              'preserved':'Git-tracked publications, frozen manifests, source replay downloads, shared engine/game/maps, unrelated edits.',
              'previous_run_statuses':old_statuses,'directories':{}}
    # Record the precise scope before deleting any data; update per completed root.
    save(out,result)
    for name in CAPTURE_ROOTS:
        result['directories'][name] = delete_generated(ROOT/name,tracked)
        save(out,result)
    result['complete'] = True;save(out,result)
    print(json.dumps({name:r for name,r in result['directories'].items()}),flush=True)


if __name__ == '__main__':main()
