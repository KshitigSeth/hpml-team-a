#!/usr/bin/env python3
"""Join original orders to strictly earlier F-1 observations using a file-offset index.

State payloads are read on demand, not retained for the whole match. The index
uses O(number of state rows) memory; this is not a multi-worker dataset loader.
"""
import argparse
import collections
import json
import pathlib
import re
import os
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


def run(states_path, commands_path, script_path, out, end_frame=None, state_mode='embedded'):
    player_teams = player_teams_from_script(script_path)
    if state_mode == 'reference':
        offsets, by_team = {}, collections.defaultdict(list)
        for row in iter_states(states_path):
            key = (row['viewTeam'], row['frame'])
            if key in offsets:
                raise ValueError(f'Duplicate state {key}')
            offsets[key] = row['phase']
            by_team[key[0]].append(key[1])
        if not offsets:
            raise ValueError('No actual state rows found')
    elif state_mode == 'embedded':
        offsets, by_team = index_states(states_path)
    else:
        raise ValueError('Unsupported state storage mode')
    max_frame = max(frame for _, frame in offsets)
    end_frame = max_frame if end_frame is None else end_frame
    out.mkdir(parents=True, exist_ok=True)
    outcomes = collections.Counter()
    by_player = collections.Counter()
    packets = set()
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
            elif (team, frame - 1) not in offsets:
                reason = "missing_predecessor_state"
            else:
                reason = "paired"
            outcomes[reason] += 1
            audit.write(json.dumps({"outcome": reason, "action": cmd}, separators=(",", ":")) + "\n")
            if reason != "paired":
                continue
            before = None
            if state_mode == 'embedded':
                states.seek(offsets[(team, frame - 1)])
                before = json.loads(states.readline())
            pair = {"state_frame": frame - 1, "state_phase": before['phase'] if before else offsets[(team, frame - 1)],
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
            packets.add(cmd["packet_index"])
            by_player[cmd["player_id"]] += 1
            first = frame if first is None else min(first, frame)
            last = frame if last is None else max(last, frame)
        for group in pending.values():
            groups.write(json.dumps(group, separators=(",", ":")) + "\n")
        group_count += len(pending)
    cadence = {}
    for team, frames in by_team.items():
        ordered = sorted(frames)
        cadence[team] = {"count": len(frames), "first_frame": ordered[0], "last_frame": ordered[-1],
                         "nonconsecutive_gaps": sum(b != a+1 for a, b in zip(ordered, ordered[1:])),
                         "unique_frame_steps": sorted({b-a for a, b in zip(ordered, ordered[1:])}),
                         "out_of_order_rows": sum(b <= a for a, b in zip(frames, frames[1:]))}
    summary = {"player_to_team": player_teams, "state_rows_all_teams": len(offsets),
               "state_rows_human_teams": sum(len(by_team[t]) for t in set(player_teams.values())),
               "state_cadence_by_team": cadence, "paired_command_records": outcomes["paired"],
               "paired_original_order_packets": len(packets),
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
