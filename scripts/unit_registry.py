#!/usr/bin/env python3
"""Work out one match's unitDefID table and translate IDs to stable unit names.

The engine numbers unit types 1..N in byte order of unit name, over the units
the game loaded for that match. Which units load depends on the game version
AND on the match's mod options (Legion on or off, extra units, ruins, ...), so
the same number means different units in different matches. Build commands
carry the number too: command ID -N means "build unit type N".

This module rebuilds the table from a version's unit manifest
(`unit_manifest.py`) plus the replay's start script, and maps IDs to names and
to a fixed cross-version vocabulary. Standard library only.

The loading rules below are a transcription of the game's
`gamedata/unitdefs.lua` and `gamedata/unitdefs_post.lua`. A manifest whose
loader file has a hash that was not audited is refused.
"""

import argparse
import collections
import contextlib
import gzip
import importlib.util
import io
import json
import pathlib
import re
import struct
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]

# sha256 of gamedata/unitdefs.lua whose file filter matches load_flags() below.
AUDITED_LOADERS = {"00285c39bbbee6651d19c5b5d42d11507c9c2a5cf60d8913bc4c4629da8cc0f4"}
# sha256 of gamedata/unitdefs_post.lua whose scavenger-copy rule matches below.
AUDITED_POST = {
    "00ca0f882096559a4d3913088c0285a553c109fbe0278113359995619a4b40f7",  # test-31368-8379d65
    "a5752c26193aa41661bc34cacd6432e8f0dab6266b175b93fd0a4955f6764544",  # test-31479-433a460
}
# Lobby defaults from modoptions.lua, used only when a start script omits a key.
DEFAULTS = {"experimentallegionfaction": "0", "ruins": "scav_only", "zombies": "disabled",
            "experimentalextraunits": "0", "scavunitsforplayers": "0", "forceallunits": "0"}
FACTIONS = {"armada": "arm", "cortex": "cor", "legion": "leg"}


def start_script(path):
    """Return the start script text stored in a .sdfz replay."""
    raw = pathlib.Path(path).read_bytes()
    data = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
    assert data[:16] == b"spring demofile\0", "not a Recoil demo"
    header_size = struct.unpack_from("<i", data, 20)[0]
    script_size = struct.unpack_from("<i", data, 304)[0]
    return data[header_size:header_size + script_size].decode("utf-8", "replace")


def _sections(script, prefix):
    found = {}
    for number, body in re.findall(r"\[" + prefix + r"(\d+)\]\s*\{(.*?)\}", script, re.S | re.I):
        found[int(number)] = {k.lower(): v.strip() for k, v in re.findall(r"(\w+)\s*=\s*([^;]*);", body)}
    return found


def match_setup(script):
    """Pull out what decides the unit table, and each player's faction."""
    block = re.search(r"\[modoptions\]\s*\{(.*?)\}", script, re.S | re.I)
    options = {k.lower(): v.strip() for k, v in re.findall(r"(\w+)\s*=\s*([^;]*);", block.group(1))} if block else {}
    game = re.search(r"gametype\s*=\s*([^;]*);", script, re.I)
    teams = _sections(script, "team")
    sides = {}
    for number, player in _sections(script, "player").items():
        if player.get("spectator", "0") == "0" and "team" in player:
            sides[number] = teams.get(int(player["team"]), {}).get("side", "").lower()
    ais = [ai.get("shortname", "") for ai in _sections(script, "ai").values()]
    return {"game_version": game.group(1).strip() if game else None, "modoptions": options,
            "player_sides": sides, "ai_names": ais}


def _bool(options, key):
    # common/springOverrides.lua: a bool option is true only when tonumber(value) == 1.
    try:
        return float(options.get(key, DEFAULTS[key])) == 1
    except ValueError:
        return False


def load_flags(options, ai_names=()):
    """Which unit folders load and whether scavenger copies are made."""
    ruins = options.get("ruins", DEFAULTS["ruins"])
    zombies = options.get("zombies", DEFAULTS["zombies"])
    legion = _bool(options, "experimentallegionfaction")
    scavengers = any("scavengers" in name.lower() for name in ai_names)
    raptors = any("raptors" in name.lower() for name in ai_names)
    copies = scavengers
    if ruins == "enabled":
        legion = scavengers = True
    if scavengers:
        legion = True
    if zombies != "disabled":
        scavengers = legion = True
    if _bool(options, "experimentalextraunits") or _bool(options, "scavunitsforplayers"):
        scavengers = legion = True
    if _bool(options, "forceallunits"):
        raptors = scavengers = legion = True
    # unitdefs_post.lua makes a "<name>_scav" copy of every unit under a narrower rule.
    copies = copies or ruins == "enabled" or _bool(options, "forceallunits") or zombies != "disabled"
    tweaks = sorted(k for k, v in options.items()
                    if re.fullmatch(r"tweakdefs\d*", k) and v not in ("", "0"))
    return {"legion": legion, "scavengers": scavengers, "raptors": raptors, "scav_copies": copies,
            # tweakdefs is arbitrary Lua run on the unit table; it can add or delete units.
            "exact": not tweaks, "tweakdefs_keys": tweaks}


def unit_names(manifest, flags):
    """Names of the units loaded for a match, in engine ID order (ID = index + 1)."""
    if manifest["loader_sha256"] not in AUDITED_LOADERS or manifest["post_sha256"] not in AUDITED_POST:
        raise ValueError("unit loader of %s was not audited; read its gamedata/unitdefs.lua and "
                         "unitdefs_post.lua before trusting a table" % manifest["game_version"])
    names = []
    for name, unit in manifest["units"].items():
        path = unit["file"]
        if ((flags["legion"] or "legion" not in path)
                and (flags["scavengers"] or "scavengers" not in path)
                and (flags["raptors"] or "raptors" not in path)):
            names.append(name)
    if flags["scav_copies"]:
        names += [n + "_scav" for n in names if not any(word in n for word in ("_scav", "critter", "raptor"))]
    # LuaTable::GetKeys sorts std::string keys, which compares bytes.
    return sorted(set(names), key=lambda n: n.encode())


def table_for(manifest, setup):
    flags = load_flags(setup["modoptions"], setup["ai_names"])
    names = unit_names(manifest, flags)
    return {"game_version": manifest["game_version"], "flags": flags, "names": names}


def name_of(table, def_id):
    return table["names"][def_id - 1] if 1 <= def_id <= len(table["names"]) else None


def translation(source, target):
    """Map each unitDefID of one match's table to the other's; None if absent there."""
    where = {name: i + 1 for i, name in enumerate(target["names"])}
    return {i + 1: where.get(name) for i, name in enumerate(source["names"])}


def build_vocabulary(manifests, previous=None):
    """Fixed name list shared by all versions. Append-only: old indices never move."""
    vocabulary = list(previous or [])
    known = set(vocabulary)
    for manifest in manifests:
        new = set(manifest["units"]) | {n + "_scav" for n in manifest["units"]}
        new = {n for n in new if not re.search(r"(_scav|critter|raptor).*_scav$", n)}
        vocabulary += sorted(new - known, key=lambda n: n.encode())
        known |= new
    return vocabulary


def canonical_ids(table, vocabulary):
    """unitDefID -> stable vocabulary index (1-based; 0 means not in the vocabulary)."""
    where = {name: i + 1 for i, name in enumerate(vocabulary)}
    return {i + 1: where.get(name, 0) for i, name in enumerate(table["names"])}


def remap_command(command_id, table):
    """Build commands are -unitDefID. Return the unit name, or None for other commands."""
    return name_of(table, -command_id) if command_id < 0 else None


def check_export(table, export):
    """Compare a predicted table with the engine's own (lua/bar_unit_table_widget.lua)."""
    engine = {int(k): v for k, v in export["units"].items()}
    predicted = {i + 1: n for i, n in enumerate(table["names"])}
    wrong = sorted(i for i in set(engine) | set(predicted) if engine.get(i) != predicted.get(i))
    return {"passed": not wrong, "engine_units": len(engine), "predicted_units": len(predicted),
            "mismatched_ids": len(wrong),
            "first_mismatches": [{"id": i, "engine": engine.get(i), "predicted": predicted.get(i)} for i in wrong[:10]]}


def annotate_commands(source, destination, table):
    """Copy a commands.jsonl, adding `build_unit` (a name) to every build command."""
    counts = collections.Counter()
    with open(source) as rows, open(destination, "x") as out:
        for line in rows:
            row = json.loads(line)
            if row["command_id"] < 0:
                row["build_unit"] = remap_command(row["command_id"], table)
                counts["build_commands"] += 1
                counts["unnamed"] += row["build_unit"] is None
            out.write(json.dumps(row, separators=(",", ":")) + "\n")
    return dict(counts)


def _parser():
    spec = importlib.util.spec_from_file_location("parse_bar_demo", ROOT / "scripts/parse_bar_demo.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_orders(demo):
    """Count (player, build unitDefID) over a replay's decoded commands."""
    parser, counts = _parser(), collections.Counter()
    with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
        parser.parse(pathlib.Path(demo), pathlib.Path(tmp))
        with open(pathlib.Path(tmp) / "commands.jsonl") as rows:
            for line in rows:
                row = json.loads(line)
                if row["command_id"] < 0:
                    counts[(row["player_id"], -row["command_id"])] += 1
    return counts


def score(names, orders, buildable):
    """How well a candidate table explains a replay's build orders.

    `buildable`: the order names a unit that some builder lists as an option.
    `one_faction`: orders that fall in each player's most common faction prefix.
    The start script's `side` is not used; players pick a faction after it is written.
    """
    result, prefixes = collections.Counter(), collections.defaultdict(collections.Counter)
    for (player, def_id), count in orders.items():
        name = names[def_id - 1] if 1 <= def_id <= len(names) else None
        result["orders"] += count
        if name is None:
            result["out_of_range"] += count
            continue
        result["buildable"] += count * (name in buildable)
        prefixes[player][name[:3]] += count
    result["one_faction"] = sum(max(c.values()) for c in prefixes.values())
    return result


def validate(manifest, demos):
    """Check predicted tables against the build orders players actually issued.

    A wrong table shifts IDs, which turns real orders into units that nothing can
    build or that belong to the other faction. Every match is also scored under
    the other flag combinations to show that the check can tell them apart.
    """
    listed = {o for unit in manifest["units"].values() for o in unit["buildoptions"]}
    # Extra-unit options add scavenger-folder units to build menus in post-processing,
    # which the manifest's raw build options do not show.
    extra = {n for n, unit in manifest["units"].items() if "scavengers" in unit["file"]}
    candidates = {}
    for legion in (False, True):
        for scavengers in (False, True):
            if scavengers and not legion:
                continue
            key = "legion=%d scavengers=%d" % (legion, scavengers)
            candidates[key] = unit_names(manifest, {"legion": legion, "scavengers": scavengers,
                                                    "raptors": False, "scav_copies": False})
    total, rows, groups = collections.Counter(), [], {}
    for demo in demos:
        setup = match_setup(start_script(demo))
        if setup["game_version"] != "Beyond All Reason " + manifest["game_version"]:
            total["skipped_other_version"] += 1
            continue
        table = table_for(manifest, setup)
        orders = build_orders(demo)
        flags = table["flags"]
        buildable = listed | extra if flags["scavengers"] else listed
        mine = score(table["names"], orders, buildable)
        others = {key: score(names, orders, buildable) for key, names in candidates.items()}
        best = max(c["buildable"] for c in others.values())
        group = "legion=%d scavengers=%d copies=%d %s" % (flags["legion"], flags["scavengers"], flags["scav_copies"],
                                                         "exact" if flags["exact"] else "tweakdefs")
        total["matches"] += 1
        counts = groups.setdefault(group, collections.Counter())
        counts["matches"] += 1
        counts.update(mine)
        counts["predicted_is_best"] += mine["buildable"] >= best
        rows.append({"replay": pathlib.Path(demo).stem, "flags": flags, "units": len(table["names"]),
                     "predicted": dict(mine), "alternatives": {k: v["buildable"] for k, v in others.items()}})
    return {"game_version": manifest["game_version"], "totals": dict(total),
            "groups": {key: dict(value) for key, value in sorted(groups.items())}, "matches": rows}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)
    one = sub.add_parser("table", help="Print one replay's unitDefID table")
    one.add_argument("--manifest", type=pathlib.Path, required=True)
    one.add_argument("--demo", type=pathlib.Path, required=True)
    check = sub.add_parser("validate", help="Check predicted tables against replay build orders")
    check.add_argument("--manifest", type=pathlib.Path, required=True)
    check.add_argument("--out", type=pathlib.Path, required=True)
    check.add_argument("demos", type=pathlib.Path, nargs="+")
    export = sub.add_parser("check-export", help="Compare a predicted table with an engine export")
    export.add_argument("--manifest", type=pathlib.Path, required=True)
    export.add_argument("--demo", type=pathlib.Path, required=True)
    export.add_argument("--export", type=pathlib.Path, required=True, help="bar_unit_table.json from the widget")
    names = sub.add_parser("annotate", help="Add unit names to the build commands of a decoded commands.jsonl")
    names.add_argument("--manifest", type=pathlib.Path, required=True)
    names.add_argument("--demo", type=pathlib.Path, required=True)
    names.add_argument("--commands", type=pathlib.Path, required=True)
    names.add_argument("--out", type=pathlib.Path, required=True)
    vocab = sub.add_parser("vocabulary", help="Write or extend the cross-version unit vocabulary")
    vocab.add_argument("--out", type=pathlib.Path, required=True)
    vocab.add_argument("manifests", type=pathlib.Path, nargs="+")
    args = ap.parse_args()
    if args.command == "table":
        table = table_for(json.loads(args.manifest.read_text()), match_setup(start_script(args.demo)))
        print(json.dumps({**table, "ids": {i + 1: n for i, n in enumerate(table["names"])}}, indent=1))
    elif args.command == "validate":
        report = validate(json.loads(args.manifest.read_text()), args.demos)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=1) + "\n")
        print(json.dumps({"totals": report["totals"], "groups": report["groups"]}, indent=1))
    elif args.command in ("check-export", "annotate"):
        table = table_for(json.loads(args.manifest.read_text()), match_setup(start_script(args.demo)))
        if args.command == "check-export":
            result = check_export(table, json.loads(args.export.read_text()))
        else:
            result = dict(annotate_commands(args.commands, args.out, table), exact=table["flags"]["exact"])
        print(json.dumps(result, indent=1))
        if result.get("passed") is False:
            raise SystemExit(1)
    else:
        existing = json.loads(args.out.read_text()) if args.out.exists() else {"versions": [], "names": []}
        previous = existing["names"]
        manifests = [json.loads(p.read_text()) for p in args.manifests]
        manifests = [m for m in manifests if m["game_version"] not in existing["versions"]]
        names = build_vocabulary(manifests, previous)
        versions = existing["versions"] + [m["game_version"] for m in manifests]
        args.out.write_text(json.dumps({"versions": versions, "names": names}, indent=0) + "\n")
        print(len(previous), "->", len(names), "names")


if __name__ == "__main__":
    main()
