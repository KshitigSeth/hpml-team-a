"""DATA-07 storage layouts.

A small synthetic match is written as plain snapshots, converted to every
derived layout and read back. No replay files and no network are needed.
"""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

try:
    import numpy as np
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


if __name__ == '__main__':
    unittest.main()
