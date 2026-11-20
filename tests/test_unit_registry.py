"""Check unitDefID tables, translation and the stable vocabulary. No network, no engine."""

import gzip
import importlib.util
import json
from pathlib import Path
import struct
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("unit_registry", ROOT / "scripts/unit_registry.py")
REGISTRY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(REGISTRY)

LOADER = next(iter(REGISTRY.AUDITED_LOADERS))
POST = next(iter(REGISTRY.AUDITED_POST))
PINNED = ROOT / "evidence/version-adapt/units-test-31368-8379d65.json"
SECOND = ROOT / "evidence/version-adapt/units-test-31479-433a460.json"


def manifest(units, version="test-1-aaaaaaa"):
    return {"game_version": version, "loader_sha256": LOADER, "post_sha256": POST,
            "units": {name: {"file": path, "buildoptions": []} for name, path in units.items()}}


SMALL = manifest({
    "armcom": "units/armcom.lua",
    "armmex": "units/armbuildings/armmex.lua",
    "cormex": "units/corbuildings/cormex.lua",
    "legmex": "units/legion/economy/legmex.lua",
    "corobligator": "units/scavengers/buildings/corobligator.lua",
    "raptor1": "units/raptors/raptor1.lua",
    "critter_ant": "units/other/critters/critter_ant.lua",
})


def table(options, units=SMALL, ais=()):
    return REGISTRY.table_for(units, {"modoptions": options, "ai_names": list(ais)})


def demo(script):
    """Smallest byte layout `start_script` reads: 352-byte header, then the script."""
    header = bytearray(352)
    header[:16] = b"spring demofile\0"
    struct.pack_into("<ii", header, 16, 5, 352)
    struct.pack_into("<i", header, 304, len(script))
    return gzip.compress(bytes(header) + script.encode())


class LoadRules(unittest.TestCase):
    def test_plain_duel_loads_no_legion_scavenger_or_raptor_units(self):
        self.assertEqual(table({})["names"], ["armcom", "armmex", "cormex", "critter_ant"])

    def test_ids_are_one_based_in_byte_order(self):
        plain = table({})
        self.assertEqual(REGISTRY.name_of(plain, 1), "armcom")
        self.assertEqual(REGISTRY.name_of(plain, 3), "cormex")
        self.assertIsNone(REGISTRY.name_of(plain, 0))
        self.assertIsNone(REGISTRY.name_of(plain, 5))
        mixed = REGISTRY.unit_names(manifest({"b_a": "units/x.lua", "b1": "units/y.lua", "ba": "units/z.lua"}),
                                    {"legion": False, "scavengers": False, "raptors": False, "scav_copies": False})
        self.assertEqual(mixed, ["b1", "b_a", "ba"])  # '1' < '_' < 'a' as bytes

    def test_legion_option_adds_legion_units_and_shifts_later_ids(self):
        legion = table({"experimentallegionfaction": "1"})
        self.assertEqual(legion["names"], ["armcom", "armmex", "cormex", "critter_ant", "legmex"])
        self.assertTrue(legion["flags"]["legion"] and not legion["flags"]["scavengers"])

    def test_bool_options_are_true_only_for_one(self):
        for value in ("0", "", "true", "2"):
            self.assertFalse(table({"experimentallegionfaction": value})["flags"]["legion"], value)

    def test_extra_unit_options_load_scavenger_files_without_copies(self):
        for key in ("experimentalextraunits", "scavunitsforplayers"):
            extra = table({key: "1"})
            self.assertIn("corobligator", extra["names"])
            self.assertIn("legmex", extra["names"])
            self.assertFalse(any(name.endswith("_scav") for name in extra["names"]))

    def test_ruins_enabled_and_force_all_units_make_scavenger_copies(self):
        ruins = table({"ruins": "enabled"})
        self.assertIn("armcom_scav", ruins["names"])
        self.assertNotIn("critter_ant_scav", ruins["names"])
        self.assertNotIn("raptor1", ruins["names"])
        forced = table({"forceallunits": "1"})
        self.assertIn("raptor1", forced["names"])
        self.assertNotIn("raptor1_scav", forced["names"])
        self.assertFalse(table({"ruins": "scav_only"})["flags"]["scav_copies"])

    def test_scavenger_ai_team_loads_everything_scavenger(self):
        self.assertTrue(table({}, ais=["ScavengersAI"])["flags"]["scav_copies"])

    def test_tweakdefs_marks_the_table_as_not_exact(self):
        self.assertTrue(table({"tweakdefs": "", "tweakdefs3": "0"})["flags"]["exact"])
        tweaked = table({"tweakdefs2": "Zm9v"})["flags"]
        self.assertFalse(tweaked["exact"])
        self.assertEqual(tweaked["tweakdefs_keys"], ["tweakdefs2"])

    def test_unaudited_loader_is_refused(self):
        changed = dict(SMALL, loader_sha256="0" * 64)
        with self.assertRaises(ValueError):
            table({}, units=changed)


class Translation(unittest.TestCase):
    def test_same_unit_keeps_its_name_across_tables(self):
        plain, legion = table({}), table({"scavunitsforplayers": "1"})
        mapping = REGISTRY.translation(plain, legion)
        for source, target in mapping.items():
            self.assertEqual(REGISTRY.name_of(plain, source), REGISTRY.name_of(legion, target))
        self.assertEqual(mapping[3], 3)   # cormex: nothing sorts before it
        self.assertEqual(mapping[4], 5)   # critter_ant moves past corobligator
        self.assertIsNone(REGISTRY.translation(legion, plain)[4])  # corobligator does not exist there

    def test_build_command_is_negative_def_id(self):
        plain = table({})
        self.assertEqual(REGISTRY.remap_command(-3, plain), "cormex")
        self.assertIsNone(REGISTRY.remap_command(10, plain))
        self.assertIsNone(REGISTRY.remap_command(-99, plain))

    def test_engine_export_check_reports_first_difference(self):
        plain = table({})
        good = {"units": {str(i + 1): n for i, n in enumerate(plain["names"])}}
        self.assertTrue(REGISTRY.check_export(plain, good)["passed"])
        good["units"]["5"] = "surprise"
        result = REGISTRY.check_export(plain, good)
        self.assertFalse(result["passed"])
        self.assertEqual(result["first_mismatches"], [{"id": 5, "engine": "surprise", "predicted": None}])

    def test_annotate_adds_names_to_build_commands_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, out = Path(tmp) / "in.jsonl", Path(tmp) / "out.jsonl"
            source.write_text('{"command_id":-3,"frame":1}\n{"command_id":10,"frame":2}\n{"command_id":-99,"frame":3}\n')
            counts = REGISTRY.annotate_commands(source, out, table({}))
            rows = [json.loads(line) for line in out.read_text().splitlines()]
        self.assertEqual(counts, {"build_commands": 2, "unnamed": 1})
        self.assertEqual(rows[0]["build_unit"], "cormex")
        self.assertNotIn("build_unit", rows[1])
        self.assertIsNone(rows[2]["build_unit"])

    def test_vocabulary_is_append_only(self):
        first = REGISTRY.build_vocabulary([SMALL])
        later = manifest({**{n: u["file"] for n, u in SMALL["units"].items()}, "aaanew": "units/aaanew.lua"}, "test-2-bbbbbbb")
        second = REGISTRY.build_vocabulary([later], first)
        self.assertEqual(second[:len(first)], first)
        self.assertEqual(second[len(first):], ["aaanew", "aaanew_scav"])
        self.assertEqual(len(set(second)), len(second))
        ids = REGISTRY.canonical_ids(table({}), second)
        self.assertEqual(second[ids[3] - 1], "cormex")
        self.assertEqual(REGISTRY.canonical_ids(table({}, units=later), second)[1], len(first) + 1)


class StartScript(unittest.TestCase):
    SCRIPT = ("[game]\n{\ngametype=Beyond All Reason test-1-aaaaaaa;\n"
              "[player0]\n{\nteam=1;\nspectator=0;\n}\n[player1]\n{\nteam=0;\nspectator=0;\n}\n"
              "[player2]\n{\nspectator=1;\n}\n"
              "[team0]\n{\nside=Armada;\n}\n[team1]\n{\nside=Cortex;\n}\n"
              "[modoptions]\n{\nExperimentalLegionFaction=1;\nruins=scav_only;\ntweakdefs=;\n}\n}\n")

    def test_reads_version_options_and_players(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.sdfz"
            path.write_bytes(demo(self.SCRIPT))
            setup = REGISTRY.match_setup(REGISTRY.start_script(path))
        self.assertEqual(setup["game_version"], "Beyond All Reason test-1-aaaaaaa")
        self.assertEqual(setup["modoptions"]["experimentallegionfaction"], "1")
        self.assertEqual(setup["modoptions"]["tweakdefs"], "")
        self.assertEqual(setup["player_sides"], {0: "cortex", 1: "armada"})
        self.assertEqual(setup["ai_names"], [])


@unittest.skipUnless(PINNED.exists() and SECOND.exists(), "version manifests not present")
class RecordedVersions(unittest.TestCase):
    """IDs below were read from engine captures and replay build orders, not from this code."""

    @classmethod
    def setUpClass(cls):
        cls.pinned, cls.second = json.loads(PINNED.read_text()), json.loads(SECOND.read_text())

    def test_pinned_plain_table_matches_captured_commanders_and_build_orders(self):
        plain = table({}, units=self.pinned)
        self.assertEqual(len(plain["names"]), 587)
        for def_id, name in ((52, "armcom"), (303, "corcom"), (158, "armmex"), (405, "cormex")):
            self.assertEqual(REGISTRY.name_of(plain, def_id), name)

    def test_pinned_extra_units_table_matches_captured_commander(self):
        extra = table({"experimentalextraunits": "1", "scavunitsforplayers": "1"}, units=self.pinned)
        self.assertEqual(len(extra["names"]), 940)
        self.assertEqual(REGISTRY.name_of(extra, 344), "corcom")

    def test_plain_tables_are_identical_across_the_two_versions(self):
        self.assertEqual(table({}, units=self.pinned)["names"], table({}, units=self.second)["names"])

    def test_option_tables_differ_across_the_two_versions(self):
        legion = {"experimentallegionfaction": "1"}
        gone = set(table(legion, units=self.pinned)["names"]) - set(table(legion, units=self.second)["names"])
        self.assertEqual(gone, {"legmext15"})
        extra = {"experimentalextraunits": "1"}
        new = set(table(extra, units=self.second)["names"]) - set(table(extra, units=self.pinned)["names"])
        self.assertEqual(new, {"corobligator"})


if __name__ == "__main__":
    unittest.main()
