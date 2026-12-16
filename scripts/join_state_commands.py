#!/usr/bin/env python3
"""Join original orders to strictly earlier F-1 observations with a disk index.

Index memory is independent of match duration. The join retains only a single
action frame's groups and reads embedded snapshots on demand.
"""
import argparse
import collections
import json
import pathlib
import re
import os
import sqlite3
import tempfile
from contextlib import closing
from state_stream import iter_states
from run_data01 import sha256


def read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def player_teams_from_script(script_path):
    result = {}
    for num, body in re.findall(r"\[player(\d+)\]\s*\{([^{}]*)\}", script_path.read_text(), re.I):
        team = re.search(r"\bteam\s*=\s*(\d+)\s*;", body, re.I)
        spec = re.search(r"\bspectator\s*=\s*(\d+)\s*;", body, re.I)
        if team and (not spec or spec[1] == "0"):
            result[int(num)] = int(team[1])
    if not result:
        raise ValueError("No active players in startscript")
    return result


def index_states(path):
    offsets = {}
    by_team = collections.defaultdict(list)
    with path.open("rb") as stream:
        while True:
            offset = stream.tell()
            line = stream.readline()
            if not line:
                break
            row = json.loads(line)
            if row.get("kind") != "state":
                continue
            key = (row["viewTeam"], row["frame"])
            if key in offsets:
                raise ValueError(f"Duplicate state {key}")
            if not isinstance(row.get("state"), dict):
                raise ValueError(f"Missing state {key}")
            offsets[key] = offset
            by_team[key[0]].append(key[1])
    if not offsets:
        raise ValueError("No actual state rows found")
    return offsets, by_team


def build_index(conn, path, state_mode):
    conn.execute("PRAGMA cache_size = -4096")
    conn.execute("PRAGMA temp_store = FILE")
    conn.execute("CREATE TABLE states (team NOT NULL, frame NOT NULL, position, PRIMARY KEY (team, frame)) WITHOUT ROWID")
    order = {}

    def entries():
        if state_mode == 'reference':
            for row in iter_states(path):
                yield row['viewTeam'], row['frame'], row['phase']
        else:
            with path.open("rb") as stream:
                while raw := stream.readline():
                    position = stream.tell() - len(raw)
                    row = json.loads(raw)
                    if row.get("kind") != "state":
                        continue
                    if not isinstance(row.get("state"), dict):
                        raise ValueError(f'Missing state {(row["viewTeam"], row["frame"])}')
                    yield row['viewTeam'], row['frame'], position

    with conn:
        for team, frame, position in entries():
            previous, inversions = order.get(team, (None, 0))
            order[team] = frame, inversions + int(previous is not None and frame <= previous)
            try:
                conn.execute("INSERT INTO states VALUES (?, ?, ?)", (team, frame, position))
            except sqlite3.IntegrityError as error:
                raise ValueError(f"Duplicate state {(team, frame)}") from error
    if not order:
        raise ValueError("No actual state rows found")

    cadence = {}
    for team, (_, inversions) in order.items():
        count, first, last = conn.execute(
            "SELECT COUNT(*), MIN(frame), MAX(frame) FROM states WHERE team = ?", (team,)
        ).fetchone()
        steps = conn.execute(
            """SELECT step, COUNT(*) FROM (
                   SELECT frame - LAG(frame) OVER (ORDER BY frame) AS step
                   FROM states WHERE team = ?
               ) WHERE step IS NOT NULL GROUP BY step ORDER BY step""", (team,)
        ).fetchall()
        cadence[team] = {"count": count, "first_frame": first, "last_frame": last,
                         "nonconsecutive_gaps": sum(n for step, n in steps if step != 1),
                         "unique_frame_steps": [step for step, _ in steps],
                         "out_of_order_rows": inversions}
    return cadence


def run(states_path, commands_path, script_path, out, end_frame=None, state_mode='embedded'):
    if state_mode not in ('embedded', 'reference'):
        raise ValueError('Unsupported state storage mode')
    player_teams = player_teams_from_script(script_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".join-index-", dir=out.parent) as work:
        with closing(sqlite3.connect(pathlib.Path(work) / "states.sqlite")) as conn:
            cadence = build_index(conn, states_path, state_mode)
            if end_frame is None:
                end_frame = max(view["last_frame"] for view in cadence.values())
            out.mkdir(parents=True, exist_ok=True)
            return write_join(conn, states_path, commands_path, player_teams, out,
                              end_frame, state_mode, cadence)


def write_join(conn, states_path, commands_path, player_teams, out, end_frame, state_mode, cadence):
    outcomes = collections.Counter()
    by_player = collections.Counter()
    packet_count = 0
    last_paired_packet = None
    first = last = None
    group_count = 0
    pending = {}
    prior_frame = None
    prior_order = None
    with states_path.open("rb") as states, \
            (out / "state_command_pairs.jsonl").open("w") as pairs, \
            (out / "state_action_groups.jsonl").open("w") as groups, \
            (out / "command_outcomes.jsonl").open("w") as audit:
        for cmd in read_jsonl(commands_path):
            frame = cmd["frame"]
            order = (cmd["packet_index"], cmd["command_index"])
            if prior_order is not None and (order <= prior_order or frame < prior_frame):
                raise ValueError("Commands must preserve increasing packet/command order and frame")
            prior_order = order
            if prior_frame is not None and frame != prior_frame:
                for group in pending.values():
                    groups.write(json.dumps(group, separators=(",", ":")) + "\n")
                group_count += len(pending)
                pending.clear()
            prior_frame = frame
            team = player_teams.get(cmd["player_id"])
            if frame <= 0:
                reason = "pregame_or_frame_zero"
            elif frame > end_frame:
                reason = "after_match_endpoint"
            elif team is None:
                reason = "unmapped_player"
            else:
                entry = conn.execute("SELECT position FROM states WHERE team = ? AND frame = ?",
                                     (team, frame - 1)).fetchone()
                reason = "paired" if entry is not None else "missing_predecessor_state"
            outcomes[reason] += 1
            audit.write(json.dumps({"outcome": reason, "action": cmd}, separators=(",", ":")) + "\n")
            if reason != "paired":
                continue
            position, = entry
            before = None
            if state_mode == 'embedded':
                states.seek(position)
                before = json.loads(states.readline())
            pair = {"state_frame": frame - 1, "state_phase": before['phase'] if before else position,
                    "action_frame": frame, "player_id": cmd["player_id"], "view_team": team,
                    "action": cmd,
                    "alignment": "GameFrame snapshot at F-1 paired with original network unit-command request at F"}
            if before is not None:
                pair['state'] = before['state']
            else:
                pair['state_ref'] = [team, frame - 1]
            pairs.write(json.dumps(pair, separators=(",", ":")) + "\n")
            key = (cmd["player_id"], frame)
            if key not in pending:
                pending[key] = {k: v for k, v in pair.items() if k != "action"}
                pending[key]["actions"] = []
            pending[key]["actions"].append(cmd)
            if cmd["packet_index"] != last_paired_packet:
                packet_count += 1
                last_paired_packet = cmd["packet_index"]
            by_player[cmd["player_id"]] += 1
            first = frame if first is None else min(first, frame)
            last = frame if last is None else max(last, frame)
        for group in pending.values():
            groups.write(json.dumps(group, separators=(",", ":")) + "\n")
        group_count += len(pending)
    summary = {"player_to_team": player_teams, "state_rows_all_teams": sum(v["count"] for v in cadence.values()),
               "state_rows_human_teams": sum(v["count"] for t, v in cadence.items() if t in player_teams.values()),
               "state_cadence_by_team": cadence, "paired_command_records": outcomes["paired"],
               "paired_original_order_packets": packet_count,
               "distinct_player_frame_action_groups": group_count,
               "paired_records_by_player": dict(by_player),
               "unmatched_commands_in_exported_frame_range": outcomes["missing_predecessor_state"] + outcomes["unmapped_player"],
               "pair_action_first_frame": first, "pair_action_last_frame": last,
               "all_states_strictly_before_actions": True, "command_outcomes": dict(outcomes),
               "command_records_accounted_for": sum(outcomes.values()), "intended_end_frame": end_frame,
               "visibility": "Current LOS plus allied units; radar-only contacts and last-seen memory omitted.",
               "limits": ["State schema is a feature subset; enemy-property visibility is not fully audited.",
                          "F-1 GameFrame observations precede that frame's main simulation update.",
                          "Original orders are requests, not proof of acceptance or execution.",
                          "Unsupported packet families are not idle labels; same-frame commands remain ordered."]}
    if state_mode == 'reference':
        summary['state_storage'] = {'format': 'state-reference-v1', 'source': os.path.relpath(states_path, out),
                                    'source_sha256': sha256(states_path), 'key': ['view_team', 'state_frame']}
    (out / "pairing_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--states", type=pathlib.Path, required=True)
    p.add_argument("--commands", type=pathlib.Path, required=True)
    p.add_argument("--startscript", type=pathlib.Path, required=True)
    p.add_argument("--out", type=pathlib.Path, required=True)
    p.add_argument("--end-frame", type=int, help="Independent intended match endpoint (inclusive)")
    p.add_argument('--state-mode', choices=('embedded', 'reference'), default='embedded')
    a = p.parse_args()
    run(a.states, a.commands, a.startscript, a.out, a.end_frame, a.state_mode)
