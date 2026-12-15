"""Audit requested order joins against a captured match, streaming state rows.

Run with --states, --commands, --startscript, --out. Commands are expanded
decoder records from one match. Visibility absence cannot establish death.
"""
import argparse
import collections
import json
import re
from pathlib import Path


def rows(path):
    with path.open() as stream:
        for line in stream:
            if line.strip():
                yield json.loads(line)


def player_teams(path):
    mapping = {}
    for index, body in re.findall(r"\[player(\d+)\]\s*\{([^{}]*)\}", path.read_text(), re.I):
        team = re.search(r"\bteam\s*=\s*(\d+)\s*;", body, re.I)
        spectator = re.search(r"\bspectator\s*=\s*(\d+)\s*;", body, re.I)
        if team and (not spectator or spectator[1] == "0"):
            mapping[int(index)] = int(team[1])
    return mapping


def audit(states_path, commands_path, startscript):
    teams = player_teams(startscript)
    commands = sorted(rows(commands_path), key=lambda c: (c["frame"], c["packet_index"], c["command_index"]))
    needed = set()
    rates = (30, 5, 2)
    for c in commands:
        team = teams.get(c["player_id"])
        for hz in rates:
            stride = 30 // hz
            frame = ((c["frame"] - 1) // stride) * stride
            if team is not None and frame >= 0:
                needed.add((team, frame))
    snapshots = {}
    # Only retain requested snapshots, never privileged audit views.
    for state in rows(states_path):
        key = (state.get("viewTeam"), state.get("frame"))
        if state.get("kind") != "state" or key not in needed:
            continue
        if state.get("phase") != "GameFrame":
            raise ValueError(f"Unexpected state phase at {key}")
        if key in snapshots:
            raise ValueError(f"Duplicate state {key}")
        snapshots[key] = {
            int(u["id"]): u.get("teamID") for u in state["state"].get("units", [])
        }
    counts = {hz: collections.Counter() for hz in rates}
    ages = {hz: collections.Counter() for hz in rates}
    traces = []
    for c in commands:
        team = teams.get(c["player_id"])
        item = {"frame": c["frame"], "packet": c["packet_index"],
                "index": c["command_index"], "player": c["player_id"], "joins": {}}
        for hz in rates:
            stride = 30 // hz
            frame = ((c["frame"] - 1) // stride) * stride
            state = snapshots.get((team, frame))
            reason = ("unknown_player" if team is None else "no_predecessor" if frame < 0
                      else "missing_snapshot" if state is None else "joined")
            counts[hz][reason] += 1
            detail = {"status": reason}
            if reason == "joined":
                age = c["frame"] - frame
                ages[hz][age] += 1
                detail.update(state_frame=frame, phase="GameFrame", age_frames=age)
                recipients = c.get("unit_ids", [])
                detail["recipients"] = []
                for unit in recipients:
                    status = ("absent_from_view" if unit not in state else
                              "own" if state[unit] == team else "other_team")
                    counts[hz]["recipient_" + status] += 1
                    detail["recipients"].append({"id": unit, "status": status})
            item["joins"][str(hz)] = detail
        traces.append(item)
    return {"command_records": len(commands), "counts": counts, "age_frames": ages,
            "traces": traces, "limits": "Presence is visibility at the sampled frame. Absence cannot establish birth, death, authorization or execution. Target lifetimes require command-specific reference decoding and engine evidence."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("states", "commands", "startscript", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.states, args.commands, args.startscript)
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["counts"]))
