#!/usr/bin/env python3
"""DATA-05 step 1: list candidate replays from the public BAR archive and
record, per replay, whether it is a candidate for extraction and why not.

Python 3 stdlib only. Two API calls are used:

  listing  https://api.bar-rts.com/replays?date=A&date=B&...   (id, time, map)
  detail   https://api.bar-rts.com/replays/<id>                (versions, players)

Engine and game version exist only in the detail record, so every listed
replay needs one detail request. Raw responses are cached under --cache so an
interrupted run resumes without refetching. The cache holds player names and
account IDs: keep it in the ignored output/ tree. The manifest written by this
script contains no names, account IDs, countries or clans.

The listing asks the archive for human duels that ended normally; the count
of replays of every kind is recorded separately for the top of the funnel.

This script covers the "listed" and "metadata compatible" stages only.
Download, content hashing, playback, extraction and validation are later
stages and are left empty here rather than guessed.
"""

import argparse
import collections
import concurrent.futures
import csv
import datetime
import hashlib
import json
import pathlib
import time
import urllib.parse
import urllib.request

API = "https://api.bar-rts.com/replays"
DEMO_BASE = "https://storage.uk.cloud.ovh.net/v1/AUTH_10286efc0d334efd917d476d7183232e/BAR/demos/"
USER_AGENT = "hpml-data05-census/0.1 (Columbia COMS 6998 class project)"
PAGE = 100
# Applied by the archive server so that only plausible candidates need a detail
# request. to_row() rechecks each condition against the detail record.
LISTING_FILTER = [("preset", "duel"), ("hasBots", "false"), ("endedNormally", "true")]

# Order matters: a replay gets the first reason that applies.
REASONS = [
    "not_duel_preset",
    "has_bots",
    "not_ended_normally",
    "reported",
    "not_two_single_player_teams",
    "no_single_winner",
    "engine_version_mismatch",
    "game_version_mismatch",
    "shorter_than_minimum",
]

COLUMNS = [
    "replay_id",
    "start_time_utc",
    "duration_s",
    "full_duration_s",
    "map_name",
    "map_file",
    "engine_version",
    "game_version",
    "preset",
    "has_bots",
    "ended_normally",
    "reported",
    "ally_teams",
    "players",
    "ais",
    "spectators",
    "winning_ally_teams",
    "faction_a",
    "faction_b",
    "skill_a",
    "skill_b",
    "skill_uncertainty_a",
    "skill_uncertainty_b",
    "winner_slot",
    "demo_file_name",
    "demo_url",
    "stage_listed",
    "stage_metadata_candidate",
    "reject_reason",
    "stage_downloaded",
    "stage_played_back",
    "stage_extracted",
    "stage_validated",
]


def fetch(url, retries=4):
    last = None
    for attempt in range(retries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except Exception as error:  # network errors are retried, then raised
            last = error
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Failed after {retries} attempts: {url}: {last}")


def list_day(day, cache, pause):
    """Return every listing row whose start time falls on one UTC day."""
    path = cache / "listing" / f"{day}.json"
    today = datetime.datetime.now(datetime.timezone.utc).date()
    if path.exists() and day < today:
        return json.loads(path.read_text())
    upper = day + datetime.timedelta(days=1)
    rows, page = [], 1
    while True:
        query = urllib.parse.urlencode(
            [("date", str(day)), ("date", str(upper)), ("limit", PAGE), ("page", page)] + LISTING_FILTER
        )
        batch = fetch(f"{API}?{query}")["data"]
        rows.extend(batch)
        if len(batch) < PAGE:
            break
        page += 1
        time.sleep(pause)
    seen, unique = set(), []
    for row in rows:  # pages can overlap if a replay is imported mid-listing
        if row["id"] not in seen:
            seen.add(row["id"])
            unique.append(row)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(unique))
    return unique


def count_all(day, cache):
    """Number of replays of every kind the archive lists for one UTC day."""
    path = cache / "count_all" / f"{day}.json"
    today = datetime.datetime.now(datetime.timezone.utc).date()
    if path.exists() and day < today:
        return json.loads(path.read_text())
    upper = day + datetime.timedelta(days=1)
    query = urllib.parse.urlencode(
        [("date", str(day)), ("date", str(upper)), ("limit", 1), ("computeTotalResults", "true")]
    )
    total = fetch(f"{API}?{query}")["totalResults"]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(total))
    return total


def detail(replay_id, cache, pause):
    path = cache / "detail" / replay_id[:2] / f"{replay_id}.json"
    if path.exists():
        return json.loads(path.read_text())
    data = fetch(f"{API}/{replay_id}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    time.sleep(pause)
    return data


def skill_value(raw):
    """The archive stores skill as text such as '[16.78]' or '16.78'."""
    if raw is None:
        return None
    try:
        return float(str(raw).strip("[]~# "))
    except ValueError:
        return None


def to_row(d, args):
    teams = d.get("AllyTeams") or []
    players = [p for t in teams for p in (t.get("Players") or [])]
    ais = [a for t in teams for a in (t.get("AIs") or [])]
    winners = [i for i, t in enumerate(teams) if t.get("winningTeam")]
    two_single = len(teams) == 2 and all(len(t.get("Players") or []) == 1 for t in teams)
    slot = [(t.get("Players") or [None])[0] for t in teams[:2]] + [None, None]
    a, b = slot[0] or {}, slot[1] or {}
    duration = (d.get("durationMs") or 0) / 1000
    file_name = d.get("fileName") or ""
    checks = {
        "not_duel_preset": d.get("preset") != "duel",
        "has_bots": bool(d.get("hasBots")) or bool(ais),
        "not_ended_normally": not d.get("gameEndedNormally"),
        "reported": bool(d.get("reported")),
        "not_two_single_player_teams": not two_single,
        "no_single_winner": len(winners) != 1,
        "engine_version_mismatch": bool(args.engine) and d.get("engineVersion") != args.engine,
        "game_version_mismatch": bool(args.game) and d.get("gameVersion") != args.game,
        "shorter_than_minimum": duration < args.min_seconds,
    }
    reason = next((name for name in REASONS if checks[name]), "")
    return {
        "replay_id": d["id"],
        "start_time_utc": d.get("startTime"),
        "duration_s": round(duration, 3),
        "full_duration_s": round((d.get("fullDurationMs") or 0) / 1000, 3),
        "map_name": (d.get("Map") or {}).get("scriptName"),
        "map_file": (d.get("Map") or {}).get("fileName"),
        "engine_version": d.get("engineVersion"),
        "game_version": d.get("gameVersion"),
        "preset": d.get("preset"),
        "has_bots": bool(d.get("hasBots")),
        "ended_normally": bool(d.get("gameEndedNormally")),
        "reported": bool(d.get("reported")),
        "ally_teams": len(teams),
        "players": len(players),
        "ais": len(ais),
        "spectators": len(d.get("Spectators") or []),
        "winning_ally_teams": len(winners),
        "faction_a": a.get("faction"),
        "faction_b": b.get("faction"),
        "skill_a": skill_value(a.get("skill")),
        "skill_b": skill_value(b.get("skill")),
        "skill_uncertainty_a": a.get("skillUncertainty"),
        "skill_uncertainty_b": b.get("skillUncertainty"),
        "winner_slot": "ab"[winners[0]] if len(winners) == 1 and winners[0] < 2 else "",
        "demo_file_name": file_name,
        "demo_url": DEMO_BASE + urllib.parse.quote(file_name) if file_name else "",
        "stage_listed": True,
        "stage_metadata_candidate": reason == "",
        "reject_reason": reason,
        "stage_downloaded": "",
        "stage_played_back": "",
        "stage_extracted": "",
        "stage_validated": "",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--start", required=True, type=datetime.date.fromisoformat, help="First UTC day, inclusive")
    parser.add_argument("--end", required=True, type=datetime.date.fromisoformat, help="Last UTC day, inclusive")
    parser.add_argument("--engine", default="2026.07.04", help="Required engine version; empty disables the check")
    parser.add_argument("--game", default="Beyond All Reason test-31368-8379d65", help="Required game version; empty disables the check")
    parser.add_argument("--min-seconds", type=float, default=300.0, help="Minimum match duration")
    parser.add_argument("--cache", type=pathlib.Path, default=pathlib.Path("output/data-05/cache"))
    parser.add_argument("--out", type=pathlib.Path, default=pathlib.Path("output/data-05/census"))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--pause", type=float, default=0.15, help="Seconds each worker waits after a request")
    args = parser.parse_args()
    assert args.start <= args.end, "--start must not be after --end"

    listed, per_day, all_per_day = {}, {}, {}
    day = args.start
    while day <= args.end:
        rows = list_day(day, args.cache, args.pause)
        per_day[str(day)] = len(rows)
        all_per_day[str(day)] = count_all(day, args.cache)
        for row in rows:
            listed.setdefault(row["id"], row)
        day += datetime.timedelta(days=1)
    duplicate_ids = sum(per_day.values()) - len(listed)

    ids = sorted(listed)
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        details = list(pool.map(lambda i: detail(i, args.cache, args.pause), ids))
    rows = sorted((to_row(d, args) for d in details), key=lambda r: (r["start_time_utc"] or "", r["replay_id"]))

    args.out.mkdir(parents=True, exist_ok=True)
    manifest = args.out / "manifest.csv"
    with manifest.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    candidates = [r for r in rows if r["stage_metadata_candidate"]]
    funnel, remaining = [], len(rows)
    for name in REASONS:
        removed = sum(r["reject_reason"] == name for r in rows)
        remaining -= removed
        funnel.append({"check": name, "removed": removed, "remaining": remaining})
    summary = {
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "first_day_utc": str(args.start),
        "last_day_utc": str(args.end),
        "required_engine": args.engine,
        "required_game": args.game,
        "minimum_seconds": args.min_seconds,
        "archive_replays_of_every_kind": sum(all_per_day.values()),
        "listing_filter": dict(LISTING_FILTER),
        "listed_replays": len(rows),
        "listing_rows_repeated_across_days": duplicate_ids,
        "metadata_candidates": len(candidates),
        "funnel_in_check_order": funnel,
        "listed_per_day": per_day,
        "archive_replays_of_every_kind_per_day": all_per_day,
        "listed_by_preset": dict(collections.Counter(r["preset"] for r in rows).most_common()),
        "listed_by_engine": dict(collections.Counter(r["engine_version"] for r in rows).most_common()),
        "listed_by_game": dict(collections.Counter(r["game_version"] for r in rows).most_common()),
        "candidate_match_hours": round(sum(r["duration_s"] for r in candidates) / 3600, 3),
        "candidate_maps": dict(collections.Counter(r["map_name"] for r in candidates).most_common()),
        "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "not_measured_here": "download success, file-content duplicates, playback, extraction, validation",
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
