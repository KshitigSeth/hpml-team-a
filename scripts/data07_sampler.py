#!/usr/bin/env python3
"""DATA-07 history sampler: window index and seeded schedules.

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

from split_replays import history_windows

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'evidence/data-05/native-v1/validated_manifest.csv'
HISTORIES = (1, 8, 32, 128)
DECISION_STRIDE = 15
PHASES = 3
STRATEGIES = ('uniform', 'match_balanced', 'match_phase_balanced')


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
