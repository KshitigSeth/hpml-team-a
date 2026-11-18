#!/usr/bin/env python3
"""Local, read-only capture dashboard; cached metadata updates at most once/minute."""
import argparse
import csv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import struct
import threading
import time

ROOT = Path(__file__).resolve().parents[1]


def read_json(path, default=None):
    try:return json.loads(path.read_text())
    except (OSError, ValueError):return {} if default is None else default


def tail(path, size=65536):
    try:
        with path.open('rb') as stream:
            stream.seek(max(0, path.stat().st_size-size))
            return stream.read(size).decode('utf-8', errors='replace').splitlines()
    except OSError:return []


class Snapshot:
    def __init__(self, root=ROOT, interval=60):
        self.root, self.interval = root, max(60, interval)
        self.base = root/'output/data-05/native-v1'
        self.evidence = root/'evidence/data-05/native-v1'
        self.cursors = read_json(self.base/'monitor.json')
        self.cached, self.next_update = None, 0
        self.lock = threading.Lock()

    def frame(self, path, diagnostic):
        """Inspect record headers only, incrementally; cap work at 0.2s/20k records."""
        latest = None
        for line in reversed(tail(diagnostic, 32768)):
            try:event = json.loads(line)
            except ValueError:continue
            value = event.get('lastFrame', event.get('frame'))
            if isinstance(value, (int, float)) and math.isfinite(value):
                latest = int(value);break
        try:
            stat = path.stat()
            if not stat.st_size:return latest
            key = str(path)
            cursor = self.cursors.get(key, self.cursors.get(path.parent.parent.name, {}))
            with path.open('rb') as stream:
                header = stream.readline(8192)
                meta = json.loads(header)
                endian = {'little':'<', 'big':'>'}[meta['byte_order']]
                if cursor.get('inode') != stat.st_ino or not len(header) <= cursor.get('offset', 0) <= stat.st_size:
                    cursor = {'inode':stat.st_ino, 'offset':len(header), 'frame':None}
                stream.seek(cursor['offset']);deadline = time.monotonic()+0.2
                for _ in range(20000):
                    if time.monotonic() > deadline or stream.tell()+20 > stat.st_size:break
                    offset = stream.tell();data = stream.read(20)
                    size, nt, ni, nn, ns = struct.unpack(endian+'5I', data)
                    if not 16 <= size <= 8*1024*1024 or offset+4+size > stat.st_size or nn < 1:break
                    numeric = offset+20+nt+4*ni
                    if numeric+4 > offset+4+size:break
                    stream.seek(numeric);value, = struct.unpack(endian+'f', stream.read(4))
                    if not math.isfinite(value):break
                    cursor.update(offset=offset+4+size, frame=int(value));stream.seek(cursor['offset'])
                self.cursors[key] = cursor
                if cursor.get('frame') is not None:latest = max(latest or 0, cursor['frame'])
        except (OSError, ValueError, KeyError, struct.error):pass
        return latest

    def resources(self):
        group = Path('/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice/hpml-data05-native-v1.service')
        def get(name):
            try:return (group/name).read_text().strip()
            except OSError:return ''
        events = dict(line.split() for line in get('memory.events').splitlines())
        cpu = get('cpu.max').split()
        return {'live':'populated 1' in get('cgroup.events'),
                'cpu_cores':round(int(cpu[0])/int(cpu[1]),2) if len(cpu)==2 and cpu[0]!='max' else None,
                'memory_bytes':int(get('memory.current') or 0),
                'memory_limit_bytes':int(get('memory.max')) if get('memory.max').isdigit() else None,
                'oom_kills':int(events.get('oom_kill',0)), 'cache_reclaims':int(events.get('max',0))}

    def build(self):
        with (self.root/'evidence/data-05/v0_matches.csv').open() as stream:
            rows = list(csv.DictReader(stream))
        pilot = min(rows,key=lambda r:float(r['duration_s']))
        rows = [pilot]+sorted((r for r in rows if r != pilot),key=lambda r:float(r['duration_s']),reverse=True)
        progress = read_json(self.base/'progress.json')
        publications = {p.stem for p in (self.evidence/'release/manifests').glob('*.json')}
        confirmed = {r['replay_id'] for r in progress.get('matches',[]) if r.get('published_commit') and r.get('validated')}
        if progress.get('completed',0) >= len(publications):confirmed |= publications
        events = []
        for line in tail(self.root/'output/data-05/native-v1.driver.log',131072):
            try:events.append(json.loads(line))
            except ValueError:pass
        active = next((e['starting_fresh_capture'] for e in reversed(events) if 'starting_fresh_capture' in e),None)
        done = any(e.get('complete') is True and e.get('remote_verified') is True for e in events)
        verified = max((e.get('matches',0) for e in events if 'remote_audited' in e),default=0)
        resources = self.resources();items = []
        for position,row in enumerate(rows,1):
            rid = row['replay_id'];run = self.base/'runs'/rid
            status = read_json(run/'status.json');manifest = read_json(run/'manifest.json')
            profile = read_json(run/'data/capture_profile.json')
            path = run/'data/bar_state_frames.native.bin'
            try:size = path.stat().st_size
            except OSError:size = 0
            frame = profile.get('last_frame')
            if frame is None and active == rid and resources['live']:frame = self.frame(path,run/'data/bar_state_command_widget.jsonl')
            target = manifest.get('expected_end_frame')
            phase = 'Queued'
            if status:phase = 'Initializing'
            if size:phase = 'Capturing'
            if profile:phase = 'Validating'
            if status.get('complete'):phase = 'Analysing'
            if (self.evidence/'matches'/(rid+'.analysis.json')).exists():phase = 'Archiving'
            if rid in publications:phase = 'Publishing'
            if rid in confirmed:phase = 'Published'
            if status.get('failure_stage'):phase = 'Failed'
            percent = min(100,round(100*(frame+1)/(target+1),1)) if frame is not None and target is not None else 0
            item = {'order':position,'replay_id':rid,'map':row['map_name'],'split':row['split'],
                    'phase':phase,'frame':frame,'target_frame':target,'percent':percent,'state_bytes':size,
                    'validated':status.get('complete',False),'started':status.get('started_unix'),
                    'finished':status.get('finished_unix'),'error':status.get('error','')}
            items.append(item)
        failure = read_json(self.base/'failure.json') if not resources['live'] else {}
        if done:phase = 'Complete — verified on GitHub'
        elif not resources['live']:phase = 'Stopped — attention needed' if failure or any(i['phase']=='Failed' for i in items) else 'Queue stopped'
        elif len(confirmed)==20:
            phase = f'Verifying GitHub release ({verified}/20)' if (self.root/'runtime/data05-native-remote-v1').exists() else 'Finalizing corpus reports'
        else:phase = next((i['phase'] for i in items if i['replay_id']==active),'Preparing queue')
        return {'updated_at':time.time(),'refresh_seconds':self.interval,'published':len(confirmed),
                'validated':sum(i['validated'] for i in items),'target':len(items),'active_id':active,
                'phase':phase,'pipeline_complete':done,'remote_verified':verified,
                'resources':resources,'matches':items,'error':failure.get('error','')}

    def get(self):
        with self.lock:
            if self.cached is None or time.monotonic() >= self.next_update:
                self.cached = self.build();self.next_update = time.monotonic()+self.interval
            return self.cached


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8787)
    parser.add_argument('--interval',type=int,default=60)
    args = parser.parse_args();snapshot = Snapshot(interval=args.interval)
    html = (ROOT/'web/capture-dashboard/index.html').read_bytes()
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split('?',1)[0]
            if path == '/':body,mime = html,'text/html; charset=utf-8'
            elif path == '/api/status':
                try:body,mime = json.dumps(snapshot.get()).encode(),'application/json'
                except Exception:
                    self.send_error(503,'Status temporarily unavailable');return
            elif path == '/favicon.ico':self.send_response(204);self.end_headers();return
            else:self.send_error(404);return
            self.send_response(200);self.send_header('Content-Type',mime)
            self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(body)
        def log_message(self,*args):pass
    server = ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    print(f'Capture dashboard: http://localhost:{args.port} (metadata cache {snapshot.interval}s)',flush=True)
    server.serve_forever()


if __name__=='__main__':main()
