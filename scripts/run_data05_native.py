#!/usr/bin/env python3
"""Twenty fresh native captures, serial validation/publication and remote audit."""
import argparse
from collections import Counter
import csv
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from analyse_data05 import analyse_run, fit_training
from data05_resource_guard import require_capture_budget as checked_capture_budget
from package_data05 import FILES, archive_file
from restore_data05 import restore_match
from run_data01 import sha256
from run_data05_match import ROOT, audit_capture, capture_state_path, require, run_match, save
from split_replays import assign_split, window_index
from validate_match import validate

VERSION = 'native-v1'
FORMAT = 'data05-native-xz-parts-v1'
EVIDENCE = ROOT / 'evidence/data-05' / VERSION
RUNS = ROOT / 'output/data-05' / VERSION / 'runs'
NATIVE_FILES = tuple('data/bar_state_frames.native.bin' if p == 'data/bar_state_frames.jsonl' else p for p in FILES) + (
    'data/capture_profile.json', 'data/springsettings.cfg')


def require_capture_budget():
    return checked_capture_budget(max_cpu=3.0)


def selected():
    rows = list(csv.DictReader((ROOT / 'evidence/data-05/v0_matches.csv').open()))
    require(len(rows) == len({r['replay_id'] for r in rows}) == 20, 'Exactly twenty frozen matches required')
    require(all(r['split'] == assign_split(r['replay_id']) for r in rows), 'Frozen match split changed')
    frozen = json.loads((ROOT / 'evidence/data-05/completion/input-provenance.json').read_text())
    for name, record in frozen['frozen_inputs'].items():
        require(sha256(ROOT / 'evidence/data-05' / name) == record['sha256'], 'Changed frozen input: '+name)
    return rows


def git(arguments, cwd=ROOT):
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_SSH_COMMAND='ssh -o BatchMode=yes -o ConnectTimeout=15')
    env['PATH'] = str(Path.home()/'.local/bin')+':'+env.get('PATH',os.defpath)
    result = subprocess.run(['git', '-c', 'pack.threads=1', '-c', 'pack.window=0', *arguments],
                            cwd=cwd, env=env, text=True, capture_output=True, timeout=1200)
    require(result.returncode == 0, 'Git '+arguments[0]+' failed: '+result.stderr[-2000:])
    return result.stdout.strip()


def checkpoint(paths, message):
    require(git(['branch', '--show-current']) == 'team-a', 'Publish only on team-a')
    allowed = {p.relative_to(ROOT).as_posix() for p in paths}
    staged = set(git(['diff', '--cached', '--name-only', '-z']).strip('\0').split('\0'))-{''}
    require(staged.issubset(allowed), 'Unrelated staged changes; refusing automatic checkpoint')
    git(['add', '--', *sorted(allowed)])
    staged = set(git(['diff', '--cached', '--name-only', '-z']).strip('\0').split('\0'))-{''}
    require(staged.issubset(allowed), 'Unexpected staged publication files')
    if staged:git(['commit', '-m', message])
    commit = git(['rev-parse', 'HEAD'])
    git(['push', 'origin', 'team-a'])
    require(git(['ls-remote', 'origin', 'refs/heads/team-a']).split()[0] == commit, 'Remote SHA mismatch')
    return commit


def package(row, run, analysis):
    rid = row['replay_id'];release = EVIDENCE / 'release'
    path = release / 'manifests' / (rid+'.json')
    require(not path.exists(), 'Published native captures are immutable')
    require(json.loads((run / 'status.json').read_text())['complete'], 'Cannot publish incomplete capture')
    files = {name:archive_file(run / name, release) for name in NATIVE_FILES}
    files['replay.sdfz'] = archive_file(ROOT / 'runtime/data05/demos' / (rid+'.sdfz'), release)
    require(files['replay.sdfz']['sha256'] == row['compressed_sha256'], 'Source replay changed')
    require(files['data/bar_state_frames.native.bin']['sha256'] == analysis['states_sha256'], 'Analysis/publication state mismatch')
    manifest = {'format':FORMAT, 'replay_id':rid, 'split':row['split'], 'metadata':row,
                'complete':True, 'fresh_capture':True, 'files':files,
                'checks':{'coverage':True, 'independent_raw_audit':True, 'engine_compatible':True}}
    path.parent.mkdir(parents=True, exist_ok=True);save(path,manifest)
    report = {name.removesuffix('.json'):json.loads((run/name).read_text()) for name in
              ('status.json','manifest.json','validation.json','independent-audit.json','engine-audit.json','metrics.json')}
    report['publication_manifest'] = path.relative_to(ROOT).as_posix()
    save(EVIDENCE / 'matches' / (rid+'.run.json'), report)
    return manifest


def finalize(rows):
    analyses = [json.loads((EVIDENCE / 'matches' / (r['replay_id']+'.analysis.json')).read_text()) for r in rows]
    require(all((a['replay_id'],a['split']) == (r['replay_id'],r['split']) for a,r in zip(analyses,rows)), 'Analysis/split mismatch')
    fitted = fit_training(analyses)
    require(fitted['training_matches'] == 14, 'Expected fourteen training matches')
    save(EVIDENCE / 'training-statistics.json',fitted)
    entries = []
    for row in rows:
        p = EVIDENCE / 'release/manifests' / (row['replay_id']+'.json')
        m = json.loads(p.read_text())
        require(m['complete'] and m['fresh_capture'] and m['metadata'] == row, 'Invalid native release match')
        entries.append({'replay_id':row['replay_id'],'split':row['split'],'manifest':p.relative_to(EVIDENCE/'release').as_posix(),'sha256':sha256(p)})
    save(EVIDENCE / 'release/index.json', {'format':FORMAT,'matches':entries,'match_count':20,
        'source_selection_sha256':sha256(ROOT/'evidence/data-05/v0_matches.csv'),
        'source_split_sha256':sha256(ROOT/'evidence/data-05/split_manifest.csv'),
        'capture_format':'bar-state-native-v1; native field deltas; thirty Hz; all perspectives',
        'compression':'Ordered XZ preset-3 parts, at most 64 MiB uncompressed per part; byte-exact restoration.'})
    subprocess.run([sys.executable,ROOT/'scripts/report_data05.py','--completion',EVIDENCE],check=True)


def verify_saved_audit(actual, path):
    # JSON object keys are strings, including the player-to-team mapping's IDs.
    require(json.loads(json.dumps(actual)) == json.loads(path.read_text()), 'Independent audit not reproducible')


def verify_release(evidence, destination, out):
    require_capture_budget();rows = selected();release = evidence/'release'
    require(not out.exists(), 'Use a fresh immutable verification report')
    index = json.loads((release/'index.json').read_text())
    require(index['match_count'] == 20 and index['source_selection_sha256'] == sha256(ROOT/'evidence/data-05/v0_matches.csv') and
            index['source_split_sha256'] == sha256(ROOT/'evidence/data-05/split_manifest.csv'), 'Release selection/split mismatch')
    entries = {m['replay_id']:m for m in index['matches']}
    require(set(entries) == {r['replay_id'] for r in rows}, 'Selected matches replaced')
    analyses, reports = [], []
    for row in rows:
        rid = row['replay_id'];entry = entries[rid]
        path = release/'manifests'/(rid+'.json')
        require(entry['manifest'] == 'manifests/'+rid+'.json' and entry['sha256'] == sha256(path), 'Match index/hash mismatch')
        manifest = json.loads(path.read_text())
        require(manifest['metadata'] == row and manifest['fresh_capture'] and set(manifest['files']) == set(NATIVE_FILES)|{'replay.sdfz'}, 'Unexpected native publication')
        restore_match(release,destination,manifest);run = destination/rid
        require(sha256(run/'replay.sdfz') == row['compressed_sha256'], 'Frozen replay differs')
        source = json.loads((run/'manifest.json').read_text())
        require(not source['reuse'] and source['capture_format'] == 'native-field', 'Old capture reused')
        for name,digest in source['source_sha256'].items():
            raw = subprocess.check_output(['git','show',source['base_commit']+':'+name],cwd=ROOT)
            require(hashlib.sha256(raw).hexdigest() == digest, 'Capture code source hash differs')
        coverage = validate(capture_state_path(run),run/'data/bar_state_command_widget.jsonl',run/'decoded/summary.json',run/'player_teams.txt',run/'paired/pairing_summary.json')
        require(coverage['valid'], 'Restored frame coverage failed')
        audit = audit_capture(run,run/'player_teams.txt')
        verify_saved_audit(audit,run/'independent-audit.json')
        require(json.loads((run/'engine-audit.json').read_text())['compatible'], 'Engine evidence failed')
        analysis = analyse_run(row,run)
        require(analysis == json.loads((evidence/'matches'/(rid+'.analysis.json')).read_text()), 'Analysis not reproducible')
        analyses.append(analysis)
        reports.append({'replay_id':rid,'split':row['split'],'passed':True,'files':len(manifest['files']),
                        'original_bytes':sum(f['bytes'] for f in manifest['files'].values()),
                        'pairs_verified':audit['pairs_verified'],'groups_verified':audit['groups_verified']})
        print(json.dumps({'remote_audited':rid,'matches':len(reports)}),flush=True)
    require(fit_training(analyses) == json.loads((evidence/'training-statistics.json').read_text()), 'Train-only fitting differs')
    actual = list(csv.DictReader((evidence/'validated_manifest.csv').open()))
    require({r['replay_id'] for r in actual} == set(entries) and len(actual) == 20, 'History metadata mismatch')
    windows = 0
    for history in (1,8,32,128):
        for rid,split,first,last in window_index(actual,history,stride=15):
            a = next(a for a in analyses if a['replay_id']==rid)
            require(split == a['split'] and 0 <= first <= last < a['actual_gameover_frame'],'History crossed match/split boundary')
            windows += 1
    result = {'passed':True,'git_commit':git(['rev-parse','HEAD']),'git_origin':git(['remote','get-url','origin']),
              'matches_verified':len(reports),'files_verified':sum(r['files'] for r in reports),
              'original_bytes_verified':sum(r['original_bytes'] for r in reports),'matches':reports,
              'train_only_statistics_reproduced':True,'actual_history_windows_verified':windows,
              'resource_profile':require_capture_budget(),'scope':'Twenty fresh full native captures restored from GitHub; no DATA03 policy certification claim.'}
    out.parent.mkdir(parents=True,exist_ok=True);save(out,result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-only',action='store_true')
    parser.add_argument('--evidence',type=Path,default=EVIDENCE)
    parser.add_argument('--restored',type=Path,default=ROOT/'runtime/data05-native-verified')
    parser.add_argument('--out',type=Path)
    args = parser.parse_args()
    if args.verify_only:
        require(args.out is not None,'Verification output required')
        verify_release(args.evidence,args.restored,args.out);return
    require(args.evidence == EVIDENCE,'Capture destination is version-pinned')
    require_capture_budget();rows = selected()
    lock = (ROOT/'output/data-05/capture.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    EVIDENCE.mkdir(parents=True,exist_ok=True);(EVIDENCE/'matches').mkdir(exist_ok=True)
    RUNS.mkdir(parents=True,exist_ok=True)
    for name in ('input-provenance.json','assets.json'):
        source = ROOT/'evidence/data-05/completion'/name;target = EVIDENCE/name
        if target.exists():require(target.read_bytes() == source.read_bytes(),'Changed pinned provenance')
        else:shutil.copyfile(source,target)
    # An initial short full-match pilot, then the longest remaining jobs.
    pilot = min(rows,key=lambda r:float(r['duration_s']))
    order = [pilot]+sorted((r for r in rows if r != pilot),key=lambda r:float(r['duration_s']),reverse=True)
    outcomes = []
    for row in order:
        require_capture_budget();rid = row['replay_id'];run = RUNS/rid
        try:
            publication = EVIDENCE/'release/manifests'/(rid+'.json')
            if publication.exists():
                require(json.loads((run/'status.json').read_text())['complete'],'Incomplete saved native capture')
                paths = [p for p in EVIDENCE.rglob('*') if p.is_file() and p.suffix != '.tmp']
                commit = checkpoint(paths,'Verify retained fresh native DATA-05 checkpoint '+rid)
                outcomes.append({'replay_id':rid,'validated':True,'published_commit':commit,'fresh_capture':True})
                save(RUNS.parent/'progress.json',{'completed':len(list((EVIDENCE/'release/manifests').glob('*.json'))),
                    'target':20,'active':None,'matches':outcomes,'resource_profile':require_capture_budget()})
                print(json.dumps({'already_published':rid}),flush=True);continue
            if run.exists():
                require((run/'status.json').exists() and json.loads((run/'status.json').read_text())['complete'],
                        'Incomplete existing native attempt; diagnose/version it before retrying')
                require(json.loads((run/'manifest.json').read_text())['capture_format'] == 'native-field', 'Legacy capture cannot be reused')
                print(json.dumps({'resuming_completed_capture_postprocessing':rid}),flush=True)
            else:
                print(json.dumps({'starting_fresh_capture':rid,'capture_format':'native-field'}),flush=True)
                run_match(row,ROOT/'runtime/engine',ROOT/'runtime/data',ROOT/'runtime/data05/demos',run,
                          timeout=14400,capture_format='native-field',cpu_limit=3.0)
            analysis = analyse_run(row,run);save(EVIDENCE/'matches'/(rid+'.analysis.json'),analysis)
            package(row,run,analysis)
            paths = [p for p in EVIDENCE.rglob('*') if p.is_file() and p.suffix != '.tmp']
            commit = checkpoint(paths,'Publish fresh native DATA-05 match '+rid)
            result = {'replay_id':rid,'validated':True,'published_commit':commit,'fresh_capture':True}
            outcomes.append(result)
            save(RUNS.parent/'progress.json',{'completed':len(list((EVIDENCE/'release/manifests').glob('*.json'))),
                'target':20,'active':None,'matches':outcomes,'resource_profile':require_capture_budget()})
            print(json.dumps(result),flush=True)
        except Exception as error:
            save(RUNS.parent/'failure.json',{'replay_id':rid,'error':str(error),'resource_profile':require_capture_budget()})
            raise
    finalize(rows)
    paths = [p for p in EVIDENCE.rglob('*') if p.is_file() and p.suffix != '.tmp']
    checkpoint(paths,'Publish twenty fresh native captures and train-only corpus statistics')
    checkout = ROOT/'runtime/data05-native-remote-v1'
    require(not checkout.exists(),'Remote verification needs a fresh checkout')
    git(['clone','--filter=blob:none','--sparse','--depth=64','--single-branch','--branch','team-a',
         'git@github.com:Na00s/hpml.git',str(checkout)])
    git(['sparse-checkout','set','scripts','lua','tests','evidence/data-05'],cwd=checkout)
    subprocess.run([sys.executable,checkout/'scripts/run_data05_native.py','--verify-only',
        '--evidence',checkout/'evidence/data-05'/VERSION,'--restored',checkout/'runtime/restored',
        '--out',EVIDENCE/'remote-verification.json'],check=True,cwd=checkout)
    checkpoint([EVIDENCE/'remote-verification.json'],'Verify all twenty native captures from fresh GitHub retrieval')
    print(json.dumps({'complete':True,'fresh_captures':20,'remote_verified':True}),flush=True)


if __name__ == '__main__':main()
