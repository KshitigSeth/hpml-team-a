#!/usr/bin/env python3
"""Verify every Rapid SDP entry against its decompressed pool file."""

import argparse
import concurrent.futures
import gzip
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import urllib.request
import zlib


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("package", type=Path)
    parser.add_argument("pool", type=Path)
    parser.add_argument("--output", type=Path, default=Path("pool_validation.json"))
    parser.add_argument("--fetch-missing", action="store_true",
                        help="Repair missing or corrupt files from the public BAR Rapid mirror")
    args = parser.parse_args()
    data = gzip.decompress(args.package.read_bytes())
    entries = []
    offset = 0
    while offset < len(data):
        length = data[offset]
        offset += 1
        name = data[offset : offset + length].decode()
        offset += length
        digest = data[offset : offset + 16].hex()
        offset += 16
        crc, size = struct.unpack_from(">II", data, offset)
        offset += 8
        entries.append({"name": name, "md5": digest, "bytes": size})

    def validate(entry, raw):
        content = gzip.decompress(raw)
        if len(content) != entry["bytes"]:
            raise ValueError("uncompressed size mismatch")
        if hashlib.md5(content).hexdigest() != entry["md5"]:
            raise ValueError("MD5 mismatch")

    def verify(entry):
        digest = entry["md5"]
        relative = f"{digest[:2]}/{digest[2:]}.gz"
        path = args.pool / relative
        try:
            validate(entry, path.read_bytes())
        except (OSError, ValueError, EOFError, zlib.error) as error:
            if not args.fetch_missing:
                return {**entry, "error": str(error)}
            try:
                with urllib.request.urlopen(f"https://repos.beyondallreason.dev/byar/pool/{relative}",
                                            timeout=60) as response:
                    raw = response.read()
                validate(entry, raw)
                path.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
                    tmp.write(raw)
                Path(tmp.name).replace(path)
            except Exception as fetch_error:
                return {**entry, "error": str(fetch_error)}
        return None

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as workers:
        failures = [result for result in workers.map(verify, entries) if result]
    summary = {
        "entries": len(entries),
        "failed": len(failures),
        "uncompressedBytes": sum(entry["bytes"] for entry in entries),
        "failures": failures,
    }
    args.output.write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    raise SystemExit(bool(failures))


if __name__ == "__main__":
    main()
