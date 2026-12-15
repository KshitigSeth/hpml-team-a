"""Count replay packet families and reconcile the pinned decoder's output.

Uses the same pinned replay header layout as parse_bar_demo.py. Reports
packet counts through the first GameOver and over the entire stream.
Unclassified message IDs remain unknown for wait-label purposes.
"""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import struct

from parse_bar_demo import TYPES


def scan(raw):
    data = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
    if data[:16] != b"spring demofile\0" or len(data) < 352:
        raise ValueError("Invalid demo header")
    version, size = struct.unpack_from("<ii", data, 16)
    engine = data[24:280].split(b"\0")[0].decode()
    if (version, size, engine) != (5, 352, "2026.07.04"):
        raise ValueError("Unsupported demo version")
    script_size, stream_size = struct.unpack_from("<ii", data, 304)
    pos = size + script_size
    end = pos + stream_size
    if script_size < 0 or stream_size <= 0 or end > len(data):
        raise ValueError("Invalid stream bounds")
    all_counts, playing = Counter(), Counter()
    frame = -1
    first_gameover = None
    while pos < end:
        if pos + 8 > end:
            raise ValueError("Truncated packet header")
        _, length = struct.unpack_from("<fI", data, pos)
        pos += 8
        if length < 1 or pos + length > end:
            raise ValueError("Truncated packet")
        packet_id = data[pos]
        pos += length
        name = TYPES.get(packet_id, str(packet_id))
        all_counts[name] += 1
        if packet_id in (1, 2):
            frame += 1
        if first_gameover is None:
            playing[name] += 1
            if packet_id == 30:
                first_gameover = frame
    return dict(all_counts=all_counts, through_first_gameover=playing,
                first_gameover_frame=first_gameover, last_frame=frame)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path)
    parser.add_argument("--decoded-summary", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    raw = args.replay.read_bytes()
    result = scan(raw)
    summary = json.loads(args.decoded_summary.read_text())
    if hashlib.sha256(raw).hexdigest() != summary["sha256"]:
        raise ValueError("Decoder summary belongs to a different replay")
    if dict(result["all_counts"]) != summary["packet_type_counts"]:
        raise ValueError("Packet counts disagree with decoder")
    if result["last_frame"] != summary["last_sim_frame"]:
        raise ValueError("Frame endpoint disagrees with decoder")
    result["decoded_order_packets_through_gameover"] = sum(
        p["network_order_packets"] for p in summary["by_player_through_first_gameover"].values()
    )
    result["decoded_records_through_gameover"] = summary["records_through_first_gameover"]
    result["coverage"] = {
        "decoded_orders": ["COMMAND", "AICOMMAND", "AICOMMANDS", "AICOMMAND_TRACKED"],
        "selection_context": ["SELECT"],
        "uninterpreted_lua": ["LUAMSG"],
        "other_ids": "Require semantic audit before a general wait label is eligible",
    }
    args.out.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
