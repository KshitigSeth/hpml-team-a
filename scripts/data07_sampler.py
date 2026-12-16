#!/usr/bin/env python3
"""DATA-07 history sampler: window index, seeded schedules and batch collation.

A window is the last `history` observations a player had at one decision
frame. Windows are indexed from the frozen DATA-05 manifest, so every window
stays inside one match, one player view and one split. Schedules are a pure
function of (seed, epoch, strategy), so a restarted or sharded run produces
the same batches.
"""
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

from data07_store import F32_COLS, N_RES, QUEUE_ABSENT, RES_KEYS, RES_KINDS, open_reader, layout_path
from split_replays import history_windows

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'evidence/data-05/native-v1/validated_manifest.csv'
STATISTICS = ROOT / 'evidence/data-05/native-v1/training-statistics.json'
HISTORIES = (1, 8, 32, 128)
DECISION_STRIDE = 15
PHASES = 3
STRATEGIES = ('uniform', 'match_balanced', 'match_phase_balanced')
UNIT_FEATURES = F32_COLS + ('queue_length',)
OWN_KEYS = ['unit.own.buildProgress', 'unit.own.capture', 'unit.own.health', 'unit.own.maxHealth', 'unit.own.paralyze',
            'unit.own.position_x', 'unit.own.position_y', 'unit.own.position_z', 'unit.own.queue_length']
OTHER_KEYS = [None] * 5 + ['unit.non_own_los.position_x', 'unit.non_own_los.position_y', 'unit.non_own_los.position_z', None]


def load_manifest(path=MANIFEST, replay_ids=None):
    """Matches in manifest order. `frames` is the actual preterminal frame count."""
    with open(path, newline='') as stream:
        rows = list(csv.DictReader(stream))
    matches = [{'replay_id': r['replay_id'], 'split': r['split'], 'frames': int(r['frames']),
                'views': sorted(int(t) for t in json.loads(r['player_to_team']).values())} for r in rows]
    if replay_ids is not None:
        known = {m['replay_id'] for m in matches}
        if set(replay_ids) - known:
            raise ValueError('Match is not in the frozen manifest')
        matches = [m for m in matches if m['replay_id'] in set(replay_ids)]
    return matches


class WindowIndex:
    """Every complete window of one history length in one split.

    The decision frames come from split_replays.history_windows, the helper
    the DATA-05 boundary checks used, so the per-match counts agree with that
    release when `observation_stride` is 1. Windows that would start before
    frame 0 or reach the terminal frame are not produced; nothing is padded.
    """

    def __init__(self, matches, history, split=None, decision_stride=DECISION_STRIDE, observation_stride=1):
        if history < 1 or decision_stride < 1 or observation_stride < 1:
            raise ValueError('History and strides must be positive')
        self.matches = [m for m in matches if split is None or m['split'] == split]
        self.history, self.split = history, split
        self.decision_stride, self.observation_stride = decision_stride, observation_stride
        span = (history - 1) * observation_stride
        match, view, last, phase, self.per_match = [], [], [], [], []
        for index, row in enumerate(self.matches):
            ends = np.array([b for _, b in history_windows(row['frames'], span + 1, decision_stride)], dtype=np.int64)
            self.per_match.append(len(ends))
            for team in row['views']:
                match.append(np.full(len(ends), index, dtype=np.int32))
                view.append(np.full(len(ends), team, dtype=np.int16))
                last.append(ends)
                phase.append((ends * PHASES // row['frames']).astype(np.int8))
        join = lambda parts, dtype: np.concatenate(parts) if parts else np.zeros(0, dtype)
        self.match, self.view = join(match, np.int32), join(view, np.int16)
        self.last, self.phase = join(last, np.int64), join(phase, np.int8)

    def __len__(self):
        return len(self.last)

    def frames(self, example):
        last = int(self.last[example])
        return list(range(last - (self.history - 1) * self.observation_stride, last + 1, self.observation_stride))

    def key(self, example):
        """Stable identity of a window; independent of index order or storage."""
        row = self.matches[int(self.match[example])]
        return (row['replay_id'], int(self.view[example]), int(self.last[example]), self.history, self.observation_stride)


def _generator(seed, epoch, strategy):
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed, epoch, STRATEGIES.index(strategy)])))


def schedule(index, seed, epoch, batch_size, strategy='match_phase_balanced', batches=None):
    """Example IDs for one epoch as an array [batches, batch_size].

    uniform               every window once per epoch, in a seeded permutation
    match_balanced        a match is drawn uniformly, then one of its windows
    match_phase_balanced  a match, then a third of that match, then a window
    The balanced strategies draw with replacement; an epoch is `batches` draws.
    """
    if strategy not in STRATEGIES:
        raise ValueError(f'Unknown strategy {strategy}')
    total = len(index)
    if total == 0:
        raise ValueError('No windows to sample')
    if batches is None:
        batches = total // batch_size
    rng, count = _generator(seed, epoch, strategy), batches * batch_size
    if strategy == 'uniform':
        if count > total:
            raise ValueError('A uniform epoch cannot repeat windows')
        return rng.permutation(total)[:count].reshape(batches, batch_size)
    cells = index.match.astype(np.int64) if strategy == 'match_balanced' else index.match.astype(np.int64) * PHASES + index.phase
    order = np.argsort(cells, kind='stable')
    values, starts, sizes = np.unique(cells[order], return_index=True, return_counts=True)
    if strategy == 'match_balanced':
        cell = rng.integers(len(values), size=count)
    else:
        present = values // PHASES
        match_ids = np.unique(present)
        chosen = match_ids[rng.integers(len(match_ids), size=count)]
        cell = np.empty(count, dtype=np.int64)
        draws = rng.random(count)
        for match_id in match_ids:
            where = np.flatnonzero(chosen == match_id)
            options = np.flatnonzero(present == match_id)
            cell[where] = options[(draws[where] * len(options)).astype(np.int64)]
    offset = (rng.random(count) * sizes[cell]).astype(np.int64)
    return order[starts[cell] + offset].reshape(batches, batch_size)


def worker_batches(batches, worker, workers):
    """Batch numbers handled by one of `workers` loaders. The split is by
    batch number, so the union over workers is the single-loader schedule."""
    if not 0 <= worker < workers:
        raise ValueError('Worker number out of range')
    return range(worker, batches, workers)


def schedule_hash(index, examples):
    """SHA-256 over the stable window identities of a batch or a schedule."""
    digest = hashlib.sha256()
    for example in np.asarray(examples).reshape(-1):
        digest.update(json.dumps(index.key(int(example))).encode())
    return digest.hexdigest()


class Normalizer:
    """Train-only moments from the DATA-05 release: z = (x - mean) / scale."""

    def __init__(self, path=STATISTICS):
        table = json.loads(Path(path).read_text())
        if table['fit_split'] != 'train':
            raise ValueError('Statistics were not fitted on the training split')
        stats = table['normalization']
        pick = lambda keys: (np.array([stats[k]['mean'] if k else 0.0 for k in keys], dtype=np.float32),
                             np.array([stats[k]['scale'] if k else 1.0 for k in keys], dtype=np.float32))
        self.own, self.other = pick(OWN_KEYS), pick(OTHER_KEYS)
        self.res = pick([f'resource.{kind}.{key}' for kind in RES_KINDS for key in RES_KEYS])
        self.time = (np.float32(stats['state.elapsed_seconds']['mean']), np.float32(stats['state.elapsed_seconds']['scale']))


def collate(windows, views, normalizer=None):
    """Pad a list of windows (each a list of Frame) into fixed arrays.

    Returns a dict:
      time         [B, H]        elapsed seconds
      resources    [B, H, 18]    the viewing player's own resources
      units        [B, H, U, 9]  UNIT_FEATURES; 0 where not valid
      feature_valid[B, H, U, 9]  own units: every captured field; other units: position only
      unit_valid   [B, H, U]     False for padding rows
      unit_id, unit_def, unit_team [B, H, U]  -1 for padding rows
    A frame with no units is all padding. Hidden fields are zeroed after
    normalization, so a consumer cannot read them by ignoring the mask.
    """
    batch, history = len(windows), len(windows[0])
    most = max(1, max(len(frame.mask) for window in windows for frame in window))
    width = len(UNIT_FEATURES)
    out = {'time': np.zeros((batch, history), np.float32), 'resources': np.zeros((batch, history, N_RES), np.float32),
           'units': np.zeros((batch, history, most, width), np.float32),
           'feature_valid': np.zeros((batch, history, most, width), bool),
           'unit_valid': np.zeros((batch, history, most), bool),
           'unit_id': np.full((batch, history, most), -1, np.int32), 'unit_def': np.full((batch, history, most), -1, np.int32),
           'unit_team': np.full((batch, history, most), -1, np.int32)}
    for b, (window, view) in enumerate(zip(windows, views)):
        if len(window) != history:
            raise ValueError('Windows in a batch must share one history length')
        for h, frame in enumerate(window):
            n = len(frame.mask)
            out['time'][b, h], out['resources'][b, h] = frame.time, frame.res
            if n == 0:
                continue
            own = frame.i32[:, 2] == view
            values = np.empty((n, width), np.float32)
            values[:, :8], values[:, 8] = frame.f32, frame.u8[:, 2]
            valid = np.zeros((n, width), bool)
            valid[:, 5:8] = True
            valid[own, :5] = True
            valid[:, 8] = own & (frame.u8[:, 1] != QUEUE_ABSENT)
            if normalizer is not None:
                mean = np.where(own[:, None], normalizer.own[0], normalizer.other[0])
                scale = np.where(own[:, None], normalizer.own[1], normalizer.other[1])
                values = (values - mean) / scale
            values[~valid] = 0.0
            out['units'][b, h, :n], out['feature_valid'][b, h, :n], out['unit_valid'][b, h, :n] = values, valid, True
            out['unit_id'][b, h, :n], out['unit_def'][b, h, :n], out['unit_team'][b, h, :n] = frame.i32.T
    if normalizer is not None:
        out['time'] = (out['time'] - normalizer.time[0]) / normalizer.time[1]
        out['resources'] = (out['resources'] - normalizer.res[0]) / normalizer.res[1]
    return out


def collate_blocks(blocks, views, normalizer=None):
    """collate() for contiguous windows read as whole slices; same output, no per-frame loop."""
    batch, history = len(blocks), len(blocks[0][0])
    most = max(1, max(int(block[0].max(initial=0)) for block in blocks))
    width = len(UNIT_FEATURES)
    out = {'time': np.zeros((batch, history), np.float32), 'resources': np.zeros((batch, history, N_RES), np.float32),
           'units': np.zeros((batch, history, most, width), np.float32),
           'feature_valid': np.zeros((batch, history, most, width), bool),
           'unit_valid': np.zeros((batch, history, most), bool),
           'unit_id': np.full((batch, history, most), -1, np.int32), 'unit_def': np.full((batch, history, most), -1, np.int32),
           'unit_team': np.full((batch, history, most), -1, np.int32)}
    steps = np.arange(history)
    for b, ((counts, time_, res, f32, i32, u8), view) in enumerate(zip(blocks, views)):
        if len(counts) != history:
            raise ValueError('Windows in a batch must share one history length')
        out['time'][b], out['resources'][b] = time_, res
        total = len(f32)
        if total == 0:
            continue
        counts = counts.astype(np.int64)
        h = np.repeat(steps, counts)
        slot = np.arange(total) - np.repeat(np.cumsum(counts) - counts, counts)
        i32 = np.asarray(i32)
        own = i32[:, 2] == view
        values = np.empty((total, width), np.float32)
        values[:, :8], values[:, 8] = f32, u8[:, 2]
        valid = np.zeros((total, width), bool)
        valid[:, 5:8] = True
        valid[own, :5] = True
        valid[:, 8] = own & (np.asarray(u8[:, 1]) != QUEUE_ABSENT)
        if normalizer is not None:
            mean = np.where(own[:, None], normalizer.own[0], normalizer.other[0])
            scale = np.where(own[:, None], normalizer.own[1], normalizer.other[1])
            values = (values - mean) / scale
        values[~valid] = 0.0
        out['units'][b, h, slot], out['feature_valid'][b, h, slot], out['unit_valid'][b, h, slot] = values, valid, True
        out['unit_id'][b, h, slot], out['unit_def'][b, h, slot], out['unit_team'][b, h, slot] = i32[:, 0], i32[:, 1], i32[:, 2]
    if normalizer is not None:
        out['time'] = (out['time'] - normalizer.time[0]) / normalizer.time[1]
        out['resources'] = (out['resources'] - normalizer.res[0]) / normalizer.res[1]
    return out


def batch_hash(batch):
    digest = hashlib.sha256()
    for name in sorted(batch):
        array = np.ascontiguousarray(batch[name])
        digest.update(name.encode() + str(array.shape).encode() + str(array.dtype).encode() + array.tobytes())
    return digest.hexdigest()


class Loader:
    """Reads scheduled windows from one derived layout and collates them."""

    def __init__(self, index, layout, root, restored=None, normalizer=None, block=False):
        self.index, self.layout, self.root, self.restored, self.normalizer = index, layout, root, restored, normalizer
        if block and (index.observation_stride != 1 or layout not in ('npy', 'czst', 'czst-shuf')):
            raise ValueError('Block reads need consecutive frames and a layout with slice access')
        self.block, self.readers = block, {}

    def reader(self, match):
        if match not in self.readers:
            replay_id = self.index.matches[match]['replay_id']
            self.readers[match] = open_reader(self.layout, layout_path(self.root, replay_id, self.layout, self.restored))
        return self.readers[match]

    def batch(self, examples):
        windows, views = [], []
        for example in examples:
            example = int(example)
            view = int(self.index.view[example])
            if self.block:
                first = int(self.index.last[example]) - self.index.history + 1
                windows.append(self.reader(int(self.index.match[example])).block(view, first, self.index.history))
                views.append(view)
                continue
            windows.append(self.reader(int(self.index.match[example])).frames(view, self.index.frames(example)))
            views.append(view)
        return (collate_blocks if self.block else collate)(windows, views, self.normalizer)

    def bytes_read(self):
        return int(sum(reader.bytes_read for reader in self.readers.values()))

    def close(self):
        for reader in self.readers.values():
            reader.close()
        self.readers = {}


def schedule_statistics(index, plan, nearby=8):
    """How concentrated and how repetitive a schedule is.

    top_match_share        largest share of draws taken by one match
    effective_matches      1 / sum(share^2); equals the match count when even
    distinct_matches       mean distinct matches per batch
    repeated_within_batch  share of draws whose window overlaps an earlier draw of the same batch
    repeated_nearby        share of draws whose window overlaps a draw in the previous `nearby` batches
    Two windows overlap when they are in the same match and view and their frame ranges intersect.
    """
    flat = plan.reshape(-1)
    counts = np.bincount(index.match[flat], minlength=len(index.matches)).astype(np.float64)
    share = counts / counts.sum()
    span = (index.history - 1) * index.observation_stride
    stream = index.match.astype(np.int64) * 4096 + index.view
    recent, within, near, distinct = [], 0, 0, []
    for batch in plan:
        seen = {}
        distinct.append(len(np.unique(index.match[batch])))
        for example in batch:
            key, last = int(stream[example]), int(index.last[example])
            if any(abs(last - other) <= span for other in seen.get(key, ())):
                within += 1
            elif any(abs(last - other) <= span for earlier in recent for other in earlier.get(key, ())):
                near += 1
            seen.setdefault(key, []).append(last)
        recent.append(seen)
        if len(recent) > nearby:
            recent.pop(0)
    return {'draws': int(flat.size), 'batches': int(len(plan)), 'matches': len(index.matches),
            'top_match_share': float(share.max()), 'effective_matches': float(1.0 / np.sum(share ** 2)),
            'distinct_matches_per_batch': float(np.mean(distinct)),
            'repeated_within_batch': within / flat.size, 'repeated_nearby': near / flat.size,
            'distinct_windows': int(len(np.unique(flat)))}


def overlap_summary(index):
    """Duplication created by overlapping windows when every window is used once."""
    span = (index.history - 1) * index.observation_stride + 1
    stride = index.decision_stride
    union = lambda count: 0 if not count else count * span if span <= stride else (count - 1) * stride + span
    covered = (sum(len(m['views']) * union(count) for m, count in zip(index.matches, index.per_match))
               if index.observation_stride == 1 else None)
    slots = len(index) * index.history
    shared = max(0, span - index.decision_stride) / span if index.observation_stride == 1 else None
    return {'windows': len(index), 'observation_slots': slots, 'distinct_observations': covered,
            'slots_per_distinct_observation': slots / covered if covered else None,
            'share_of_window_shared_with_next': shared}
