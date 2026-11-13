#!/usr/bin/env python3
"""DATA-05 step 3: freeze a whole-match train/validation/test split, choose
the first representative matches, and describe the corpus.

Split rule. A match's split depends only on its replay ID:

    x = first 8 bytes of SHA-256("data05-split-v1:" + replay_id) as a fraction
    x < 0.10 -> test, x < 0.20 -> validation, otherwise train

One exception: matches listed in DEVELOPMENT_MATCHES were already used for
development before the split was frozen and are always train.

Consequences: both player perspectives and every history window of a match
share one split; adding matches later never moves an existing match; anyone
can recompute the assignment without this file.

History windows must be built per match with history_windows(), which never
yields a window that leaves the match. tests/test_split.py checks this.

Python 3 stdlib only. Player identities are read from the local detail cache
only to count repeat players; no identity is written to any output.
"""

import argparse
import collections
import csv
import hashlib
import json
import pathlib
import statistics

SPLIT_SALT = "data05-split-v1"
PICK_SALT = "data05-v0-pick"
TEST_SHARE = 0.10
VALIDATION_SHARE = 0.10
SIM_HZ = 30
SPLITS = ("train", "validation", "test")
# Matches that were inspected or trained on before this split existed. They
# cannot serve as held-out data, so they are train regardless of the hash.
# d2b6...: the DATA-01 match, used by the B01 and B02 fixtures. The hash rule
# alone would have placed it in test.
DEVELOPMENT_MATCHES = frozenset({"d2b6b16a453a0b1db4c263d5aa0bc683"})
SPLIT_COLUMNS = [
    "replay_id",
    "split",
    "in_v0",
    "start_time_utc",
    "duration_s",
    "frames",
    "map_name",
    "map_file",
    "engine_version",
    "game_version",
    "faction_a",
    "faction_b",
    "mean_skill",
    "duration_band",
    "skill_band",
    "compressed_sha256",
    "demo_url",
]


def fraction(salt, replay_id):
    digest = hashlib.sha256(f"{salt}:{replay_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def assign_split(replay_id):
    if replay_id in DEVELOPMENT_MATCHES:
        return "train"
    x = fraction(SPLIT_SALT, replay_id)
    if x < TEST_SHARE:
        return "test"
    if x < TEST_SHARE + VALIDATION_SHARE:
        return "validation"
    return "train"


def frame_count(duration_s):
    """Frames 0..N at 30 Hz for a match of the reported duration.

    This is an estimate from archive metadata. For the 20 first-release
    matches it is within 10 frames of the decoded game end. A loader must
    take the real frame range from the extracted match, not from here."""
    return int(round(float(duration_s) * SIM_HZ)) + 1


def history_windows(frames, history, stride=1):
    """Yield (first_frame, last_frame) for every length-`history` window that
    lies wholly inside one match of `frames` frames. A match shorter than the
    history yields nothing; it is never padded with another match."""
    assert history >= 1 and stride >= 1
    for last in range(history - 1, frames, stride):
        yield last - history + 1, last


def window_index(rows, history, stride=1):
    """Yield (replay_id, split, first_frame, last_frame) across matches."""
    for row in rows:
        for first, last in history_windows(int(row["frames"]), history, stride):
            yield row["replay_id"], row["split"], first, last


def band(value, cuts, names=("low", "mid", "high")):
    return names[sum(value > c for c in cuts)]


def tercile_cuts(values):
    ordered = sorted(values)
    return ordered[len(ordered) // 3], ordered[2 * len(ordered) // 3]


def choose_first_matches(rows, count, required, quota, per_cell, per_map):
    """Deterministic greedy pick. Candidates are visited in a fixed hash
    order and accepted while their split quota, duration-by-skill cell and
    map still have room. `required` IDs are taken first."""
    by_id = {r["replay_id"]: r for r in rows}
    order = [by_id[i] for i in required if i in by_id]
    order += sorted((r for r in rows if r["replay_id"] not in required), key=lambda r: fraction(PICK_SALT, r["replay_id"]))
    chosen, splits, cells, maps = [], collections.Counter(), collections.Counter(), collections.Counter()
    for row in order:
        if len(chosen) == count:
            break
        cell = (row["duration_band"], row["skill_band"])
        forced = row["replay_id"] in required
        if not forced and (
            splits[row["split"]] >= quota[row["split"]] or cells[cell] >= per_cell or maps[row["map_name"]] >= per_map
        ):
            continue
        chosen.append(row)
        splits[row["split"]] += 1
        cells[cell] += 1
        maps[row["map_name"]] += 1
    return chosen


def describe(rows):
    hours = sum(float(r["duration_s"]) for r in rows) / 3600
    durations = sorted(float(r["duration_s"]) / 60 for r in rows)
    return {
        "matches": len(rows),
        "match_hours": round(hours, 2),
        "player_hours": round(2 * hours, 2),
        "frames": sum(int(r["frames"]) for r in rows),
        "median_minutes": round(statistics.median(durations), 1) if durations else None,
        "distinct_maps": len({r["map_name"] for r in rows}),
        "duration_band": dict(collections.Counter(r["duration_band"] for r in rows)),
        "skill_band": dict(collections.Counter(r["skill_band"] for r in rows)),
        "faction_slots": dict(collections.Counter(f for r in rows for f in (r["faction_a"], r["faction_b"])).most_common()),
        "top_maps": dict(collections.Counter(r["map_name"] for r in rows).most_common(8)),
    }


def player_overlap(rows, cache):
    """Aggregate repeat-player counts. Returns None if the cache is absent."""
    players = collections.defaultdict(set)
    appearances = collections.Counter()
    for row in rows:
        path = cache / "detail" / row["replay_id"][:2] / f"{row['replay_id']}.json"
        if not path.exists():
            return None
        for team in json.loads(path.read_text()).get("AllyTeams") or []:
            for player in team.get("Players") or []:
                key = player.get("userId")
                players[key].add(row["split"])
                appearances[key] += 1
    counts = sorted(appearances.values())
    held_out = {k for k, s in players.items() if s & {"validation", "test"}}
    return {
        "distinct_players": len(players),
        "median_matches_per_player": statistics.median(counts),
        "most_matches_by_one_player": counts[-1],
        "players_in_more_than_one_split": sum(len(s) > 1 for s in players.values()),
        "held_out_players_also_in_train": sum("train" in players[k] for k in held_out),
        "held_out_players": len(held_out),
        "note": "Matches, not players, are the split unit. Repeat players across splits are expected and are reported so a player-held-out test can be added later.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--manifest", type=pathlib.Path, default=pathlib.Path("output/data-05/census/manifest.csv"))
    parser.add_argument("--downloads", type=pathlib.Path, default=pathlib.Path("output/data-05/downloads/downloads.csv"))
    parser.add_argument("--cache", type=pathlib.Path, default=pathlib.Path("output/data-05/cache"))
    parser.add_argument("--out", type=pathlib.Path, default=pathlib.Path("output/data-05/split"))
    parser.add_argument("--first", type=int, default=20, help="Size of the first release")
    parser.add_argument("--require", action="append", default=["d2b6b16a453a0b1db4c263d5aa0bc683"], help="Replay ID that must be in the first release (default: the DATA-01 match)")
    args = parser.parse_args()

    with args.manifest.open(newline="") as stream:
        manifest = {r["replay_id"]: r for r in csv.DictReader(stream)}
    with args.downloads.open(newline="") as stream:
        downloads = {r["replay_id"]: r for r in csv.DictReader(stream)}

    excluded, seen_content, rows = collections.Counter(), set(), []
    for replay_id in sorted(manifest):
        m, d = manifest[replay_id], downloads.get(replay_id)
        if m["stage_metadata_candidate"] != "True":
            excluded["metadata:" + m["reject_reason"]] += 1
        elif d is None or d["downloaded"] != "True":
            excluded["download_failed"] += 1
        elif d["structurally_complete"] != "True":
            excluded["file_incomplete"] += 1
        elif d["content_sha256"] in seen_content:
            excluded["duplicate_content"] += 1
        else:
            seen_content.add(d["content_sha256"])
            rows.append(
                {
                    "replay_id": replay_id,
                    "split": assign_split(replay_id),
                    "in_v0": False,
                    "start_time_utc": m["start_time_utc"],
                    "duration_s": m["duration_s"],
                    "frames": frame_count(m["duration_s"]),
                    "map_name": m["map_name"],
                    "map_file": m["map_file"],
                    "engine_version": m["engine_version"],
                    "game_version": m["game_version"],
                    "faction_a": m["faction_a"],
                    "faction_b": m["faction_b"],
                    "mean_skill": round((float(m["skill_a"]) + float(m["skill_b"])) / 2, 2),
                    "compressed_sha256": d["compressed_sha256"],
                    "demo_url": m["demo_url"],
                }
            )
    assert rows, "No eligible matches"
    duration_cuts = tercile_cuts([float(r["duration_s"]) for r in rows])
    skill_cuts = tercile_cuts([r["mean_skill"] for r in rows])
    for row in rows:
        row["duration_band"] = band(float(row["duration_s"]), duration_cuts, ("short", "medium", "long"))
        row["skill_band"] = band(row["mean_skill"], skill_cuts)

    quota = {"train": args.first - 2 * round(args.first * 0.15), "validation": round(args.first * 0.15), "test": round(args.first * 0.15)}
    first = choose_first_matches(rows, args.first, args.require, quota, per_cell=-(-args.first // 9), per_map=2)
    for row in first:
        row["in_v0"] = True

    args.out.mkdir(parents=True, exist_ok=True)
    rows.sort(key=lambda r: (r["start_time_utc"], r["replay_id"]))
    for name, subset in (("split_manifest.csv", rows), ("v0_matches.csv", [r for r in rows if r["in_v0"]])):
        with (args.out / name).open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=SPLIT_COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(subset)

    first_rows = [r for r in rows if r["in_v0"]]
    summary = {
        "split_rule": f'SHA-256("{SPLIT_SALT}:" + replay_id), first 8 bytes as a fraction; <{TEST_SHARE} test, <{TEST_SHARE + VALIDATION_SHARE} validation, else train',
        "development_matches_forced_to_train": sorted(DEVELOPMENT_MATCHES),
        "eligible_matches": len(rows),
        "excluded_before_split": dict(excluded),
        "duration_tercile_cuts_s": duration_cuts,
        "mean_skill_tercile_cuts": skill_cuts,
        "all": describe(rows),
        "by_split": {s: describe([r for r in rows if r["split"] == s]) for s in SPLITS},
        "first_release": {
            "requested": args.first,
            "chosen": len(first_rows),
            "required_ids": args.require,
            "split_quota": quota,
            "by_split": dict(collections.Counter(r["split"] for r in first_rows)),
            "description": describe(first_rows),
            "maps_needed": sorted({r["map_file"] for r in first_rows}),
        },
        "repeat_players": player_overlap(rows, args.cache),
        "split_manifest_sha256": hashlib.sha256((args.out / "split_manifest.csv").read_bytes()).hexdigest(),
        "v0_matches_sha256": hashlib.sha256((args.out / "v0_matches.csv").read_bytes()).hexdigest(),
        "not_done_here": "playback, extraction and validation of these matches; normalization statistics (fit on train only once features exist)",
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
