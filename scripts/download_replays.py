#!/usr/bin/env python3
"""DATA-05 step 2: download candidate replays, check each file, find duplicates.

Reads the census manifest, downloads every metadata candidate that is not
already on disk, and records for each file:

  - compressed size and SHA-256 (what the archive serves)
  - SHA-256 of the decompressed demo (same recording, different compression)
  - the demo header's engine version and 16-byte game ID
  - whether the header's declared script and packet-stream sizes fit the file

Three duplicate checks are reported: identical compressed files, identical
decompressed content, and different archive IDs that carry the same engine
game ID (the same match recorded or imported twice).

Python 3 stdlib only. Nothing here runs the game; playback is a later stage.
"""

import argparse
import collections
import concurrent.futures
import csv
import gzip
import hashlib
import json
import pathlib
import struct
import time
import urllib.request

USER_AGENT = "hpml-data05-census/0.1 (Columbia COMS 6998 class project)"
MAGIC = b"spring demofile\0"
COLUMNS = [
    "replay_id",
    "downloaded",
    "error",
    "compressed_bytes",
    "compressed_sha256",
    "content_bytes",
    "content_sha256",
    "header_engine_version",
    "header_game_id",
    "header_matches_archive_id",
    "structurally_complete",
]


def inspect(raw):
    """Return header facts for one demo file given its bytes as served."""
    content = gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
    if content[:16] != MAGIC:
        raise ValueError("not a spring demo file")
    version, header_size = struct.unpack_from("<ii", content, 16)
    engine = content[24:280].split(b"\0")[0].decode(errors="replace")
    game_id = content[280:296].hex()
    script_size, stream_size = struct.unpack_from("<ii", content, 304)
    complete = (
        version == 5
        and script_size > 0
        and stream_size > 0
        and header_size + script_size + stream_size <= len(content)
    )
    return {
        "content_bytes": len(content),
        "content_sha256": hashlib.sha256(content).hexdigest(),
        "header_engine_version": engine,
        "header_game_id": game_id,
        "structurally_complete": complete,
    }


def fetch_one(row, demos, pause):
    replay_id = row["replay_id"]
    path = demos / f"{replay_id}.sdfz"
    record = dict.fromkeys(COLUMNS, "")
    record["replay_id"] = replay_id
    try:
        if not path.exists():
            request = urllib.request.Request(row["demo_url"], headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=120) as response:
                data = response.read()
            partial = path.with_suffix(".part")
            partial.write_bytes(data)
            partial.rename(path)  # a killed run never leaves a truncated .sdfz
            time.sleep(pause)
        raw = path.read_bytes()
        record.update(
            downloaded=True,
            compressed_bytes=len(raw),
            compressed_sha256=hashlib.sha256(raw).hexdigest(),
            **inspect(raw),
        )
        record["header_matches_archive_id"] = record["header_game_id"] == replay_id
    except Exception as error:
        record.update(downloaded=False, error=f"{type(error).__name__}: {error}"[:200])
    return record


def groups(records, key):
    found = collections.defaultdict(list)
    for record in records:
        if record["downloaded"] and record[key]:
            found[record[key]].append(record["replay_id"])
    return sorted(ids for ids in found.values() if len(ids) > 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--manifest", type=pathlib.Path, default=pathlib.Path("output/data-05/census/manifest.csv"))
    parser.add_argument("--demos", type=pathlib.Path, default=pathlib.Path("output/data-05/demos"))
    parser.add_argument("--out", type=pathlib.Path, default=pathlib.Path("output/data-05/downloads"))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--pause", type=float, default=0.1)
    args = parser.parse_args()

    with args.manifest.open(newline="") as stream:
        rows = [r for r in csv.DictReader(stream) if r["stage_metadata_candidate"] == "True"]
    assert rows, "No metadata candidates in manifest"
    assert len({r["replay_id"] for r in rows}) == len(rows), "Duplicate replay IDs in manifest"
    args.demos.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        records = list(pool.map(lambda r: fetch_one(r, args.demos, args.pause), rows))
    records.sort(key=lambda r: r["replay_id"])

    with (args.out / "downloads.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)

    engines = {r["replay_id"]: r["engine_version"] for r in rows}
    ok = [r for r in records if r["downloaded"]]
    summary = {
        "candidates": len(rows),
        "downloaded": len(ok),
        "failed": [{"replay_id": r["replay_id"], "error": r["error"]} for r in records if not r["downloaded"]],
        "structurally_incomplete": [r["replay_id"] for r in ok if not r["structurally_complete"]],
        "header_engine_differs_from_archive": [
            r["replay_id"] for r in ok if r["header_engine_version"] != engines[r["replay_id"]]
        ],
        "header_game_id_equals_archive_id": sum(bool(r["header_matches_archive_id"]) for r in ok),
        "duplicate_compressed_files": groups(records, "compressed_sha256"),
        "duplicate_decompressed_content": groups(records, "content_sha256"),
        "duplicate_engine_game_ids": groups(records, "header_game_id"),
        "compressed_bytes_total": sum(r["compressed_bytes"] for r in ok),
        "content_bytes_total": sum(r["content_bytes"] for r in ok),
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
