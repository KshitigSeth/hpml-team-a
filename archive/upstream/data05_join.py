#!/usr/bin/env python3
"""Put the F-1 state back into each DATA-05 pair row.

The native-v1 release stores pairs with a state_ref [view_team, state_frame] and the states in
bar_state_frames.native.bin. B01-B04 read pair rows that carry their state, so this writes one
gzipped JSONL per match with the state embedded, plus replay_id and split.

Pairs are in state_frame order, so states are streamed once and each frame's pairs are written
as soon as that frame has been read.

    python scripts/data05_join.py --release-root ../data05-native --out output/data05/pairs
"""

import argparse
import csv
import gzip
import json
import pathlib
import sys
import time


def join_match(restored, replay_id, split, iter_states, out_path):
    """Write the embedded pairs for one match. Returns (rows written, missing refs)."""
    pairs_path = restored / replay_id / "paired/state_command_pairs.jsonl"
    states_path = restored / replay_id / "data/bar_state_frames.native.bin"
    pending = [json.loads(line) for line in open(pairs_path)]
    i, written, missing = 0, 0, 0
    frame_states = {}
    current = None
    tmp = out_path.with_suffix(".tmp")
    with gzip.open(tmp, "wt", compresslevel=3) as out:

        def flush(frame):
            # write every pair whose snapshot is this frame, in the original row order
            nonlocal i, written, missing
            while i < len(pending) and pending[i]["state_frame"] <= frame:
                row = pending[i]
                state = frame_states.get(row["view_team"]) if row["state_frame"] == frame else None
                if state is None:
                    missing += 1
                else:
                    row = dict(row, state=state, replay_id=replay_id, split=split)
                    out.write(json.dumps(row, separators=(",", ":")) + "\n")
                    written += 1
                i += 1

        for st in iter_states(states_path):
            if st.get("kind", "state") != "state":
                continue
            frame = st["frame"]
            if frame != current:
                if current is not None:
                    flush(current)
                frame_states, current = {}, frame
                if i >= len(pending):
                    break
            if i < len(pending) and pending[i]["state_frame"] <= frame:
                frame_states[st["viewTeam"]] = st["state"]
        if current is not None:
            flush(current)
        missing += len(pending) - i
    tmp.rename(out_path)
    return written, missing


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--release-root", required=True, help="team-a checkout with output/data-05/native-restored")
    p.add_argument("--out", default="output/data05/pairs")
    p.add_argument("--only", nargs="*", help="replay ids to process (default all)")
    args = p.parse_args()
    root = pathlib.Path(args.release_root)
    sys.path.insert(0, str(root / "scripts"))
    from state_stream import iter_states  # Team A's reader for the native format

    restored = root / "output/data-05/native-restored"
    rows = list(csv.DictReader(open(root / "evidence/data-05/native-v1/validated_manifest.csv")))
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    for r in rows:
        rid = r["replay_id"]
        if args.only and rid not in args.only:
            continue
        t0 = time.time()
        n, miss = join_match(restored, rid, r["split"], iter_states, out / f"{rid}.jsonl.gz")
        summary[rid] = {"split": r["split"], "rows": n, "missing_state": miss, "seconds": round(time.time() - t0, 1)}
        print(rid, r["split"], n, "rows", miss, "missing", f"{time.time() - t0:.0f} s", flush=True)
    (out / "join_summary.json").write_text(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    main()
