import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from refit_data05_unit_statistics import add_units, resolve


class UnitStatisticsTests(unittest.TestCase):
    def test_match_scoped_ids(self):
        self.assertEqual(resolve({'vocabulary_ids': [8, 9]}, 2), '9')
        self.assertEqual(resolve({'vocabulary_ids': [9, 8]}, 1), '9')
        for value in (None, False, 0, -1, 3, 1.5, float('nan')):
            with self.assertRaises(ValueError):
                resolve({'vocabulary_ids': [8, 9]}, value)
        with self.assertRaises(ValueError):
            resolve({'vocabulary_ids': [0]}, 1)

    def test_visibility_and_terminal_masks(self):
        rows = [
            {'viewTeam': 0, 'frame': 0, 'state': {'units': [
                {'teamID': 0, 'defID': 1, 'position': [1, 2, 3], 'health': 0, 'queue': {}},
                {'teamID': 1, 'defID': 2, 'position': [4, 5, 6], 'health': 999}]}},
            {'viewTeam': 0, 'frame': 1, 'state': {'units': [{'defID': 999}]}},
            {'viewTeam': 2, 'frame': 0, 'state': {'units': [{'defID': 999}]}}
        ]
        moments, counts = add_units(rows, {0, 1}, 1, {'vocabulary_ids': [8, 9]})
        self.assertEqual(counts, {'own': 1, 'non_own_los': 1})
        self.assertEqual(moments['own:8']['health']['mean'], 0)
        self.assertEqual(moments['own:8']['queue_length']['mean'], 0)
        self.assertNotIn('health', moments['non_own_los:9'])
        self.assertEqual(moments['non_own_los:9']['position_x']['mean'], 4)

    def test_missing_stays_missing(self):
        rows = [{'viewTeam': 0, 'frame': 0, 'state': {'units': [{'teamID': 0, 'defID': 1}]}}]
        moments, _ = add_units(rows, {0}, 1, {'vocabulary_ids': [8]})
        self.assertEqual(moments['own:8']['health']['count'], 0)
        self.assertEqual(moments['own:8']['health']['missing'], 1)
        self.assertEqual(moments['own:8']['health']['scale'], 1)


if __name__ == '__main__':
    unittest.main()
