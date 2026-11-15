"""Commit and push only one verified match's immutable publication artifacts."""
import json
import os
from pathlib import Path
import subprocess
from package_data05 import FILES
from run_data01 import sha256
from run_data05_match import ROOT, require, save


def publication_paths(row, root=ROOT):
    release = root / 'output/data-05/release'
    path = release / 'manifests' / (row['replay_id'] + '.json')
    manifest = json.loads(path.read_text())
    require(manifest['metadata'] == row and manifest['complete'], 'publication is not the frozen validated match')
    require(set(manifest['checks']) == {'coverage', 'independent_raw_audit', 'engine_compatible'}, 'missing publication checks')
    require(manifest['split'] == row['split'] and all(manifest['checks'].values()), 'publication checks or split failed')
    require(set(manifest['files']) == set(FILES) | {'replay.sdfz'}, 'unexpected publication file set')
    analysis_path = root / 'evidence/data-05/completion/matches' / (row['replay_id'] + '.analysis.json')
    report_path = root / 'evidence/data-05/completion/matches' / (row['replay_id'] + '.run.json')
    analysis = json.loads(analysis_path.read_text())
    report = json.loads(report_path.read_text())
    require(report['status']['complete'] and report['status']['replay_id'] == row['replay_id'], 'missing validated run report')
    require((analysis['replay_id'], analysis['split']) == (row['replay_id'], row['split']), 'analysis identity mismatch')
    for name, key in [('data/bar_state_frames.jsonl', 'states_sha256'), ('decoded/commands.jsonl', 'commands_sha256'), ('decoded/command_packets.jsonl', 'packets_sha256')]:
        require(manifest['files'][name]['sha256'] == analysis[key], 'statistics/publication source mismatch')
    paths = {path, analysis_path, report_path}
    for record in manifest['files'].values():
        for part in record['parts']:
            relative = Path(part['path'])
            require(relative.parts == ('parts', part['sha256'] + '.xz'), 'unsafe or non-addressed archive part')
            source = release / relative
            require(source.stat().st_size == part['bytes'] and sha256(source) == part['sha256'], 'archive part failed checksum before publication')
            paths.add(source)
    return sorted(path.relative_to(root).as_posix() for path in paths)


def checkpoint_match(row, root=ROOT):
    paths = publication_paths(row, root)
    environment = os.environ.copy()
    environment['PATH'] = str(Path.home() / '.local/bin') + ':' + environment.get('PATH', os.defpath)
    environment['GIT_TERMINAL_PROMPT'] = '0'
    environment['GIT_SSH_COMMAND'] = 'ssh -o BatchMode=yes -o ConnectTimeout=15'
    def git(arguments, check=True):
        result = subprocess.run(['git', '-c', 'pack.threads=1', '-c', 'pack.window=0', *arguments],
                                cwd=root, env=environment, text=True, capture_output=True, timeout=1200)
        if check and result.returncode:
            raise RuntimeError(f'Git checkpoint failed ({arguments[0]}): {result.stderr[-1500:]}')
        return result
    require(git(['branch', '--show-current']).stdout.strip() == 'team-a', 'publication must stay on team-a')
    staged = set(git(['diff', '--cached', '--name-only', '-z']).stdout.strip('\0').split('\0')) - {''}
    require(staged.issubset(paths), 'unrelated staged changes: refusing to include them in an automatic checkpoint')
    git(['add', '--', *paths])
    staged = set(git(['diff', '--cached', '--name-only', '-z']).stdout.strip('\0').split('\0')) - {''}
    require(staged.issubset(paths), 'checkpoint index contains unrelated changes')
    if staged:
        git(['commit', '-m', 'Publish validated DATA-05 match ' + row['replay_id']])
    commit = git(['rev-parse', 'HEAD']).stdout.strip()
    git(['push', 'origin', 'team-a'])
    remote = git(['ls-remote', '--exit-code', 'origin', 'refs/heads/team-a']).stdout.split()[0]
    require(remote == commit, 'remote checkpoint SHA did not verify')
    result = {'replay_id': row['replay_id'], 'data_commit': commit, 'remote_verified': True,
              'publication_manifest_sha256': sha256(root / 'output/data-05/release/manifests' / (row['replay_id'] + '.json'))}
    state = root / 'output/data-05/publication-status.json'
    previous = json.loads(state.read_text()) if state.exists() else {'matches': {}}
    previous['matches'][row['replay_id']] = result
    save(state, previous)
    print(json.dumps({'checkpointed': row['replay_id'], 'commit': commit, 'remote_verified': True}), flush=True)
    return result
