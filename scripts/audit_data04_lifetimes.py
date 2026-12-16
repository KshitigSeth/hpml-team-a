"""Measure observed entity presence around requests in one captured match.

Target references must be supplied by the caller after interpreting the command
schema. Visibility intervals do not establish engine birth or death.
"""
import argparse
import collections
import json
from pathlib import Path
from audit_data04 import rows, player_teams


def audit(states, commands, startscript, targets):
    teams = player_teams(startscript)
    orders = list(rows(commands))
    requested = collections.defaultdict(set)
    for c in orders:
        team = teams.get(c["player_id"])
        if team is not None:
            requested[team].update(map(int, c["unit_ids"]))
            key = f'{c["packet_index"]}:{c["command_index"]}'
            requested[team].update(targets.get(key, []))
    spans = {}
    previous_frame = {}
    for row in rows(states):
        team = row.get("viewTeam")
        if row.get("kind") != "state" or team not in requested:
            continue
        frame = int(row["frame"])
        if frame <= previous_frame.get(team, -1):
            raise ValueError("State frames must increase per view")
        previous_frame[team] = frame
        for unit in row["state"].get("units", []):
            uid = int(unit["id"])
            if uid not in requested[team]:
                continue
            key = (team, uid)
            intervals = spans.setdefault(key, [])
            if intervals and intervals[-1][1] == frame - 1:
                intervals[-1][1] = frame
            else:
                intervals.append([frame, frame])
    results = []
    for c in orders:
        team = teams.get(c["player_id"])
        key = f'{c["packet_index"]}:{c["command_index"]}'
        refs = []
        for role, ids in (("recipient", c["unit_ids"]), ("target", targets.get(key, []))):
            for uid in ids:
                intervals = spans.get((team, int(uid)), [])
                frame = c["frame"] - 1
                present = any(a <= frame <= b for a, b in intervals)
                refs.append(dict(role=role, id=uid, present_at_predecessor=present,
                                 observed_intervals=intervals))
        results.append(dict(packet=c["packet_index"], index=c["command_index"],
                            frame=c["frame"], view_team=team, references=refs,
                            target_reviewed=key in targets))
    return {"orders": results, "limits": "Intervals describe exported visibility only. Hidden, dead, never seen and missing data can look alike. IDs may be reused. Unreviewed targets are unknown."}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("states", "commands", "startscript", "targets", "out"):
        p.add_argument("--" + name, type=Path, required=True)
    a = p.parse_args()
    result = audit(a.states, a.commands, a.startscript, json.loads(a.targets.read_text()))
    a.out.write_text(json.dumps(result, indent=2) + "\n")
