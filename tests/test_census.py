"""Check DATA-05 census filtering on synthetic archive records. No network."""

import argparse
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("census", ROOT / "scripts/census_replays.py")
CENSUS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CENSUS)

ARGS = argparse.Namespace(engine="E1", game="G1", min_seconds=300.0)


def record(**changes):
    def team(winning, name):
        player = {"name": name, "userId": 7, "faction": "Armada", "skill": "[20.5]", "skillUncertainty": 3.0}
        return {"winningTeam": winning, "Players": [player], "AIs": []}

    base = {
        "id": "abc",
        "fileName": "2026-01-01_Some Map_E1.sdfz",
        "engineVersion": "E1",
        "gameVersion": "G1",
        "startTime": "2026-01-01T00:00:00.000Z",
        "durationMs": 600000,
        "fullDurationMs": 650000,
        "gameEndedNormally": True,
        "hasBots": False,
        "preset": "duel",
        "reported": False,
        "Map": {"scriptName": "Some Map", "fileName": "some_map"},
        "Spectators": [],
        "AllyTeams": [team(True, "first"), team(False, "second")],
    }
    base.update(changes)
    return base


class CensusTests(unittest.TestCase):
    def test_compatible_duel_is_a_candidate(self):
        row = CENSUS.to_row(record(), ARGS)
        self.assertTrue(row["stage_metadata_candidate"])
        self.assertEqual(row["reject_reason"], "")
        self.assertEqual(row["winner_slot"], "a")
        self.assertEqual(row["skill_a"], 20.5)
        self.assertTrue(row["demo_url"].endswith("2026-01-01_Some%20Map_E1.sdfz"))

    def test_each_rejection_is_reported(self):
        both_win = record()
        both_win["AllyTeams"][1]["winningTeam"] = True
        three_players = record()
        three_players["AllyTeams"][0]["Players"].append({"name": "third"})
        cases = {
            "not_duel_preset": record(preset="team"),
            "has_bots": record(hasBots=True),
            "not_ended_normally": record(gameEndedNormally=False),
            "reported": record(reported=True),
            "not_two_single_player_teams": three_players,
            "no_single_winner": both_win,
            "engine_version_mismatch": record(engineVersion="E2"),
            "game_version_mismatch": record(gameVersion="G2"),
            "shorter_than_minimum": record(durationMs=299000),
        }
        self.assertEqual(sorted(cases), sorted(CENSUS.REASONS))
        for reason, data in cases.items():
            row = CENSUS.to_row(data, ARGS)
            self.assertEqual(row["reject_reason"], reason)
            self.assertFalse(row["stage_metadata_candidate"])

    def test_first_applicable_reason_wins(self):
        row = CENSUS.to_row(record(engineVersion="E2", gameVersion="G2", durationMs=1000), ARGS)
        self.assertEqual(row["reject_reason"], "engine_version_mismatch")

    def test_empty_version_requirement_disables_the_check(self):
        loose = argparse.Namespace(engine="", game="", min_seconds=300.0)
        self.assertTrue(CENSUS.to_row(record(engineVersion="E9", gameVersion="G9"), loose)["stage_metadata_candidate"])

    def test_manifest_row_has_no_player_identity(self):
        row = CENSUS.to_row(record(), ARGS)
        self.assertEqual(list(row), CENSUS.COLUMNS)
        text = " ".join(str(value) for value in row.values())
        for private in ("first", "second"):
            self.assertNotIn(private, text.replace("Some Map", ""))
        self.assertFalse({"name", "userId", "countryCode", "clanId"} & set(row))

    def test_later_stages_are_left_empty(self):
        row = CENSUS.to_row(record(), ARGS)
        for stage in ("stage_downloaded", "stage_played_back", "stage_extracted", "stage_validated"):
            self.assertEqual(row[stage], "")


if __name__ == "__main__":
    unittest.main()
