"""DATA-07 storage layouts and history sampler.

A small synthetic match is written as plain snapshots, converted to every
derived layout and read back. No replay files and no network are needed. The
window-count check reads the committed DATA-05 manifest and boundary report.
"""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

try:
    import numpy as np
    import data07_sampler as sampler
    import data07_store as store
except ImportError as error:  # numpy is required for DATA-07 only
    raise unittest.SkipTest(f'DATA-07 needs numpy: {error}')

OPTIONAL = {'parquet': 'pyarrow', 'czst': 'zstandard', 'czst-shuf': 'zstandard', 'jsonl-zst': 'zstandard'}
VISIBILITY = 'allied plus current LOS only; radar-only and last-seen contacts omitted'


def available(layout):
    return layout not in OPTIONAL or importlib.util.find_spec(OPTIONAL[layout]) is not None


def f32(value):
    return float(np.float32(value))


def unit(identity, team, frame, queue):
    row = {'buildProgress': f32(min(1.0, 0.1 * frame)), 'capture': 0.0, 'defID': float(100 + identity % 7),
           'health': f32(1000.5 - 3.25 * frame), 'id': float(identity), 'los': {'los': True, 'radar': True, 'typed': True},
           'maxHealth': 1000.5, 'paralyze': 0.0, 'position': [f32(10.1 * identity), 254.5, f32(7.3 * frame)],
           'teamID': float(team)}
    if queue is not None:
        row['queue'] = queue
    return row


def command(tag):
    return {'id': -158.0, 'tag': float(tag), 'params': [5024.0, f32(254.98), 2112.0, 0.0],
            'options': {'alt': False, 'coded': 32.0, 'ctrl': False, 'internal': False, 'meta': False, 'right': False, 'shift': True}}


def synthetic_rows(frames=48):
    """Three perspectives. Team 0 starts with nothing, gains units, loses one,
    and sees an enemy without its queue. Team 2 is Gaia and stays empty."""
    for frame in range(frames):
        for view in (0, 1, 2):
            units = []
            if view == 0 and frame >= 3:
                units.append(unit(11, 0, frame, {}))
                units.append(unit(12, 0, frame, [command(t) for t in range(1, 2 + frame % 4)]))
                if frame < 30:  # destroyed at frame 30
                    units.append(unit(13, 0, frame, {}))
                if 20 <= frame < 40:  # enemy in line of sight, queue not exported
                    units.append(unit(21, 1, frame, None))
            if view == 1:
                units.extend(unit(20 + k, 1, frame, {}) for k in range(1, 2 + frame % 5))
            resources = {kind: {key: f32(frame * (k + 1) + view) for k, key in enumerate(store.RES_KEYS)}
                         for kind in store.RES_KINDS}
            yield {'kind': 'state', 'phase': 'GameFrame', 'frame': float(frame), 'timeSeconds': f32(frame / 30),
                   'viewTeam': float(view), 'state': {'teamID': float(view), 'allyTeamID': float(view), 'resources': resources,
                                                      'units': units if units else {}, 'visibility': VISIBILITY}}


def write_source(path, rows):
    with open(path, 'w') as stream:
        for row in rows:
            stream.write(store.dumps(row) + '\n')


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls.directory.name)
        cls.source = cls.root / 'restored/m1/data/bar_state_frames.native.bin'
        cls.source.parent.mkdir(parents=True)
        write_source(cls.source, synthetic_rows())
        cls.layouts = [layout for layout in store.FORMATS[1:] if available(layout)]
        for layout in cls.layouts:
            store.convert(cls.source, store.layout_path(cls.root, 'm1', layout), layout)
        cls.matches = [{'replay_id': 'm1', 'split': 'train', 'frames': 45, 'views': [0, 1]}]

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()


class StorageTest(Fixture):
    def test_column_layouts_rebuild_every_snapshot(self):
        for layout in self.layouts:
            if layout in ('jsonl', 'jsonl-zst'):
                continue
            with self.subTest(layout=layout):
                self.assertEqual(store.verify_lossless(self.source, layout, store.layout_path(self.root, 'm1', layout)), 48 * 3)

    def test_text_layouts_keep_every_line(self):
        expected = [store.dumps(row) for row in synthetic_rows()]
        lines = (self.root / 'jsonl/m1/states.jsonl').read_text().splitlines()
        self.assertEqual(lines, expected)

    def test_every_reader_returns_the_same_frames(self):
        reference = None
        for layout in ['native'] + self.layouts:
            reader = store.open_reader(layout, store.layout_path(self.root, 'm1', layout, self.root / 'restored'))
            frames = reader.frames(0, [0, 3, 29, 30, 39, 40])
            digest = [(float(f.time), f.res.tobytes(), f.f32.tobytes(), f.i32.tobytes(), f.u8.tobytes(), f.mask.tobytes())
                      for f in frames]
            reader.close()
            reference = reference or digest
            self.assertEqual(digest, reference, layout)
        self.assertEqual([len(item[5]) // 2 for item in reference], [0, 3, 4, 3, 3, 2])

    def test_empty_unit_list_and_nonempty_objects_are_rejected(self):
        row = next(synthetic_rows(1))
        row['state']['units'] = []
        with self.assertRaises(ValueError):
            store.encode_state(row)
        row['state']['units'] = [unit(1, 0, 0, {'unexpected': 1.0})]
        with self.assertRaises(ValueError):
            store.encode_state(row)
        row['state']['units'] = [unit(1.5, 0, 0, {})]
        with self.assertRaises(ValueError):
            store.encode_state(row)

    def test_empty_queue_object_absent_queue_and_list_stay_distinct(self):
        rows = [r for r in synthetic_rows() if r['frame'] == 25 and r['viewTeam'] == 0]
        frame = store.encode_state(rows[0])
        self.assertEqual(frame.u8[:, 1].tolist(), [store.QUEUE_EMPTY_OBJECT, store.QUEUE_LIST, store.QUEUE_EMPTY_OBJECT,
                                                   store.QUEUE_ABSENT])
        self.assertEqual(frame.u8[:, 2].tolist(), [0, 2, 0, 0])
        self.assertEqual(store.decode_state(25, 0, frame, 0, VISIBILITY), rows[0])


class WindowTest(unittest.TestCase):
    def test_counts_match_the_data05_boundary_report(self):
        report = json.loads((ROOT / 'evidence/data-05/native-v1/actual-history-boundary-checks.json').read_text())
        matches = sampler.load_manifest()
        total = 0
        for history in sampler.HISTORIES:
            index = sampler.WindowIndex(matches, history)
            expected = {c['replay_id']: c['windows_checked'] for c in report['checks'] if c['history'] == history}
            self.assertEqual({m['replay_id']: n for m, n in zip(index.matches, index.per_match)}, expected)
            self.assertEqual(len(index), 2 * sum(index.per_match))
            total += sum(index.per_match)
        self.assertEqual(total, 174046)

    def test_windows_stay_inside_one_match_view_and_split(self):
        matches = sampler.load_manifest()
        for split, count in (('train', 14), ('validation', 3), ('test', 3)):
            index = sampler.WindowIndex(matches, 128, split=split)
            self.assertEqual(len(index.matches), count)
            self.assertTrue(all(m['split'] == split for m in index.matches))
            frames = np.array([m['frames'] for m in index.matches])[index.match]
            self.assertTrue((index.last - 127 >= 0).all() and (index.last < frames).all())
        train = {m['replay_id'] for m in sampler.WindowIndex(matches, 1, split='train').matches}
        held = {m['replay_id'] for s in ('validation', 'test') for m in sampler.WindowIndex(matches, 1, split=s).matches}
        self.assertFalse(train & held)

    def test_short_match_and_observation_stride(self):
        short = [{'replay_id': 's', 'split': 'train', 'frames': 100, 'views': [0, 1]}]
        self.assertEqual(len(sampler.WindowIndex(short, 128)), 0)
        index = sampler.WindowIndex(short, 8, observation_stride=5)
        self.assertEqual(index.frames(0), [0, 5, 10, 15, 20, 25, 30, 35])
        self.assertEqual(index.key(0), ('s', 0, 35, 8, 5))
        self.assertTrue((index.last < 100).all())
        with self.assertRaises(ValueError):
            sampler.schedule(sampler.WindowIndex(short, 128), 1, 0, 4)


class ScheduleTest(unittest.TestCase):
    def setUp(self):
        self.matches = [{'replay_id': f'm{i}', 'split': 'train', 'frames': frames, 'views': [0, 1]}
                        for i, frames in enumerate((900, 3000, 30000))]
        self.index = sampler.WindowIndex(self.matches, 8)

    def test_same_seed_same_batches_and_restart(self):
        for strategy in sampler.STRATEGIES:
            first = sampler.schedule(self.index, 11, 2, 16, strategy, batches=40)
            again = sampler.schedule(self.index, 11, 2, 16, strategy, batches=40)
            self.assertTrue((first == again).all())
            self.assertEqual(sampler.schedule_hash(self.index, first[25:]), sampler.schedule_hash(self.index, again[25:]))
            self.assertFalse((first == sampler.schedule(self.index, 12, 2, 16, strategy, batches=40)).all())
            self.assertFalse((first == sampler.schedule(self.index, 11, 3, 16, strategy, batches=40)).all())

    def test_worker_shards_cover_the_schedule_once(self):
        plan = sampler.schedule(self.index, 5, 0, 8, 'match_phase_balanced', batches=37)
        for workers in (1, 2, 4):
            numbers = sorted(n for w in range(workers) for n in sampler.worker_batches(len(plan), w, workers))
            self.assertEqual(numbers, list(range(37)))
        with self.assertRaises(ValueError):
            sampler.worker_batches(37, 4, 4)

    def test_uniform_epoch_uses_each_window_once(self):
        plan = sampler.schedule(self.index, 3, 0, 32, 'uniform')
        self.assertEqual(len(np.unique(plan)), plan.size)
        with self.assertRaises(ValueError):
            sampler.schedule(self.index, 3, 0, 32, 'uniform', batches=len(self.index))

    def test_balancing_stops_the_long_match_dominating(self):
        share = {}
        for strategy in sampler.STRATEGIES:
            plan = sampler.schedule(self.index, 9, 0, 64, strategy, batches=60)
            share[strategy] = sampler.schedule_statistics(self.index, plan)
        self.assertGreater(share['uniform']['top_match_share'], 0.8)
        for strategy in ('match_balanced', 'match_phase_balanced'):
            self.assertLess(share[strategy]['top_match_share'], 0.37)
            self.assertGreater(share[strategy]['effective_matches'], 2.95)
        plan = sampler.schedule(self.index, 9, 0, 64, 'match_phase_balanced', batches=60)
        cells = np.bincount(self.index.match[plan.reshape(-1)] * 3 + self.index.phase[plan.reshape(-1)], minlength=9)
        self.assertLess(cells.max() / cells.min(), 1.25)

    def test_overlap_summary(self):
        summary = sampler.overlap_summary(sampler.WindowIndex(self.matches[:1], 128))
        self.assertAlmostEqual(summary['share_of_window_shared_with_next'], 113 / 128)
        self.assertEqual(sampler.overlap_summary(sampler.WindowIndex(self.matches[:1], 1))['slots_per_distinct_observation'], 1.0)


class BatchTest(Fixture):
    def loader(self, layout, history, **options):
        return sampler.Loader(sampler.WindowIndex(self.matches, history), layout, self.root, self.root / 'restored', **options)

    def test_batches_are_identical_across_layouts_and_read_paths(self):
        for history in (1, 8, 32):
            index = sampler.WindowIndex(self.matches, history)
            plan = sampler.schedule(index, 4, 0, 6, 'match_phase_balanced', batches=3)
            hashes = set()
            for layout in ['native'] + self.layouts:
                for block in (False, True):
                    if block and layout not in ('npy', 'czst', 'czst-shuf'):
                        continue
                    loader = sampler.Loader(index, layout, self.root, self.root / 'restored', block=block)
                    hashes.add(tuple(sampler.batch_hash(loader.batch(batch)) for batch in plan))
                    loader.close()
            self.assertEqual(len(hashes), 1, history)

    def test_padding_masks_and_hidden_fields(self):
        loader = self.loader('npy', 8)
        index = loader.index
        pick = lambda view, last: int(np.flatnonzero((index.view == view) & (index.last == last))[0])
        batch = loader.batch([pick(0, 7), pick(0, 37), pick(1, 22)])
        loader.close()
        self.assertEqual(batch['units'].shape, (3, 8, 5, 9))
        # Frames 0..2 of team 0 have no units: all padding, ids -1, nothing valid.
        self.assertFalse(batch['unit_valid'][0, :3].any())
        self.assertTrue((batch['unit_id'][0, :3] == -1).all())
        self.assertEqual(batch['unit_valid'][0].sum(axis=1).tolist(), [0, 0, 0, 3, 3, 3, 3, 3])
        # Frame 30 of team 0: unit 13 is gone, enemy 21 remains with position only.
        row = batch['unit_id'][1, 0].tolist()
        self.assertEqual(row[:3], [11, 12, 21])
        enemy = batch['feature_valid'][1, 0, 2]
        self.assertEqual(enemy.tolist(), [False] * 5 + [True] * 3 + [False])
        self.assertTrue((batch['units'][1, 0, 2, :5] == 0).all() and batch['units'][1, 0, 2, 8] == 0)
        self.assertTrue(batch['feature_valid'][1, 0, 0].all())
        self.assertEqual(batch['units'][1, 0, 1, 8], 1 + 30 % 4)
        self.assertFalse(batch['feature_valid'][~batch['unit_valid']].any())

    def test_normalization_is_finite_and_keeps_hidden_values_zero(self):
        normalizer = sampler.Normalizer()
        self.assertTrue((normalizer.res[1] > 0).all() and (normalizer.own[1] > 0).all())
        raw = self.loader('npy', 8)
        scaled = self.loader('npy', 8, normalizer=normalizer, block=True)
        examples = sampler.schedule(raw.index, 1, 0, 6, 'uniform', batches=1)[0]
        a, b = raw.batch(examples), scaled.batch(examples)
        raw.close(), scaled.close()
        self.assertTrue(np.isfinite(b['units']).all() and np.isfinite(b['resources']).all())
        self.assertTrue((a['feature_valid'] == b['feature_valid']).all())
        self.assertTrue((b['units'][~b['feature_valid']] == 0).all())
        own = a['feature_valid'][..., 2]
        health = a['units'][..., 2][own]
        expected = (health - normalizer.own[0][2]) / normalizer.own[1][2]
        self.assertTrue(np.allclose(b['units'][..., 2][own], expected))

    def test_block_reads_need_consecutive_frames(self):
        index = sampler.WindowIndex(self.matches, 4, observation_stride=3)
        with self.assertRaises(ValueError):
            sampler.Loader(index, 'npy', self.root, block=True)
        with self.assertRaises(ValueError):
            sampler.Loader(sampler.WindowIndex(self.matches, 4), 'jsonl', self.root, block=True)


if __name__ == '__main__':
    unittest.main()
