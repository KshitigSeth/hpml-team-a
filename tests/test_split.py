"""Check the DATA-05 split rule and that history windows stay inside one match.

Synthetic matches only; no network and no replay files needed.
"""

import collections
import gzip
import importlib.util
from pathlib import Path
import struct
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SPLIT = load("split_replays")
# Real archive replay IDs and the split each was published with.
PUBLISHED = {
    "d702b16aabf1a8720cc6e71be1cf344e": "train",
    "870db16ad54adfe9bd37c8e573a64179": "test",
    "481bb16a63bec06f26387bd0710dbffd": "validation"
}
DOWNLOAD = load("download_replays")


def matches(count, frames=200):
    rows = []
    for i in range(count):
        replay_id = f"{i:032x}"
        rows.append({"replay_id": replay_id, "split": SPLIT.assign_split(replay_id), "frames": frames + i % 7})
    return rows


class SplitRuleTests(unittest.TestCase):
    def test_assignment_depends_only_on_the_replay_id(self):
        first = {r["replay_id"]: r["split"] for r in matches(500)}
        again = {r["replay_id"]: r["split"] for r in reversed(matches(500))}
        self.assertEqual(first, again)

    def test_adding_matches_never_moves_an_existing_match(self):
        small = {r["replay_id"]: r["split"] for r in matches(300)}
        large = {r["replay_id"]: r["split"] for r in matches(3000)}
        for replay_id, split in small.items():
            self.assertEqual(large[replay_id], split)

    def test_every_match_is_in_exactly_one_split(self):
        by_split = collections.defaultdict(set)
        for row in matches(2000):
            self.assertIn(row["split"], SPLIT.SPLITS)
            by_split[row["split"]].add(row["replay_id"])
        self.assertFalse(by_split["train"] & by_split["validation"])
        self.assertFalse(by_split["train"] & by_split["test"])
        self.assertFalse(by_split["validation"] & by_split["test"])

    def test_shares_are_near_eighty_ten_ten(self):
        counts = collections.Counter(r["split"] for r in matches(20000))
        self.assertAlmostEqual(counts["test"] / 20000, 0.10, delta=0.01)
        self.assertAlmostEqual(counts["validation"] / 20000, 0.10, delta=0.01)
        self.assertAlmostEqual(counts["train"] / 20000, 0.80, delta=0.015)

    def test_published_assignments_do_not_change(self):
        # Guards against an accidental change to the salt or the thresholds.
        for replay_id, split in PUBLISHED.items():
            self.assertEqual(SPLIT.assign_split(replay_id), split)

    def test_development_match_is_train_despite_its_hash(self):
        data01 = "d2b6b16a453a0b1db4c263d5aa0bc683"
        self.assertIn(data01, SPLIT.DEVELOPMENT_MATCHES)
        self.assertLess(SPLIT.fraction(SPLIT.SPLIT_SALT, data01), SPLIT.TEST_SHARE)
        self.assertEqual(SPLIT.assign_split(data01), "train")


class WindowBoundaryTests(unittest.TestCase):
    def test_window_never_leaves_its_match(self):
        rows = matches(40)
        frames = {r["replay_id"]: r["frames"] for r in rows}
        for history in (1, 8, 32, 128):
            for replay_id, _, first, last in SPLIT.window_index(rows, history, stride=3):
                self.assertEqual(last - first + 1, history)
                self.assertGreaterEqual(first, 0)
                self.assertLess(last, frames[replay_id])

    def test_window_never_mixes_splits(self):
        rows = matches(200)
        split_of = {r["replay_id"]: r["split"] for r in rows}
        seen = collections.defaultdict(set)
        for replay_id, split, _, _ in SPLIT.window_index(rows, 32, stride=16):
            self.assertEqual(split, split_of[replay_id])
            seen[replay_id].add(split)
        self.assertTrue(seen)
        self.assertTrue(all(len(s) == 1 for s in seen.values()))

    def test_match_shorter_than_history_yields_nothing(self):
        self.assertEqual(list(SPLIT.history_windows(frames=10, history=32)), [])
        self.assertEqual(list(SPLIT.history_windows(frames=32, history=32)), [(0, 31)])

    def test_concatenating_matches_would_cross_a_boundary(self):
        # Shows what the per-match rule prevents: sliding one window over two
        # matches laid end to end produces windows that span both.
        a, b, history = 50, 50, 8
        correct = len(list(SPLIT.history_windows(a, history))) + len(list(SPLIT.history_windows(b, history)))
        naive = len(list(SPLIT.history_windows(a + b, history)))
        self.assertEqual(naive - correct, history - 1)


class FirstReleaseTests(unittest.TestCase):
    def rows(self):
        out = []
        for i, row in enumerate(matches(400)):
            row.update(
                duration_band=("short", "medium", "long")[i % 3],
                skill_band=("low", "mid", "high")[(i // 3) % 3],
                map_name=f"map{i % 25}",
            )
            out.append(row)
        return out

    def test_pick_respects_quota_cells_and_maps(self):
        rows = self.rows()
        quota = {"train": 14, "validation": 3, "test": 3}
        chosen = SPLIT.choose_first_matches(rows, 20, [], quota, per_cell=3, per_map=2)
        self.assertEqual(len(chosen), 20)
        self.assertEqual(dict(collections.Counter(r["split"] for r in chosen)), quota)
        self.assertLessEqual(max(collections.Counter(r["map_name"] for r in chosen).values()), 2)
        cells = collections.Counter((r["duration_band"], r["skill_band"]) for r in chosen)
        self.assertLessEqual(max(cells.values()), 3)

    def test_pick_is_repeatable_and_keeps_required_match(self):
        rows = self.rows()
        quota = {"train": 14, "validation": 3, "test": 3}
        required = [rows[123]["replay_id"]]
        one = [r["replay_id"] for r in SPLIT.choose_first_matches(rows, 20, required, quota, 3, 2)]
        two = [r["replay_id"] for r in SPLIT.choose_first_matches(list(reversed(rows)), 20, required, quota, 3, 2)]
        self.assertEqual(one, two)
        self.assertIn(required[0], one)


class DemoInspectionTests(unittest.TestCase):
    def demo(self, script=b"[game]{}", stream=b"\x02" * 9, declared_stream=None):
        header = bytearray(352)
        header[:16] = DOWNLOAD.MAGIC
        struct.pack_into("<ii", header, 16, 5, 352)
        header[24:34] = b"2026.07.04"
        header[280:296] = bytes(range(16))
        struct.pack_into("<ii", header, 304, len(script), len(stream) if declared_stream is None else declared_stream)
        return bytes(header) + script + stream

    def test_header_fields_are_read(self):
        facts = DOWNLOAD.inspect(gzip.compress(self.demo()))
        self.assertEqual(facts["header_engine_version"], "2026.07.04")
        self.assertEqual(facts["header_game_id"], bytes(range(16)).hex())
        self.assertTrue(facts["structurally_complete"])

    def test_truncated_stream_is_flagged(self):
        self.assertFalse(DOWNLOAD.inspect(self.demo(declared_stream=5000))["structurally_complete"])

    def test_same_recording_recompressed_has_same_content_hash(self):
        fast = DOWNLOAD.inspect(gzip.compress(self.demo(), compresslevel=1))
        best = DOWNLOAD.inspect(gzip.compress(self.demo(), compresslevel=9))
        self.assertEqual(fast["content_sha256"], best["content_sha256"])

    def test_non_demo_file_is_rejected(self):
        with self.assertRaises(ValueError):
            DOWNLOAD.inspect(b"<html>not found</html>")


if __name__ == "__main__":
    unittest.main()
