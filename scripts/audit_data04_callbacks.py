"""Compare request occurrences with diagnostic callbacks conservatively.

Exact signatures provide candidate matches only. Callback presence does not
prove execution, and absence does not prove rejection.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
from audit_data04 import rows


def signature(frame, unit, command, params):
    return frame, unit, command, tuple(params)


def compare(commands, events):
    requested, callbacks = Counter(), Counter()
    for c in commands:
        for unit in c["unit_ids"]:
            requested[signature(c["frame"], unit, c["command_id"], c["params"])] += 1
    for event in events:
        if event.get("kind") != "command":
            continue
        c = event["command"]
        for unit in c["unitIDs"]:
            callbacks[signature(event["frame"], unit, c["commandID"], c["params"])] += 1
    matched = sum((requested & callbacks).values())
    return {
        "requested_unit_occurrences": sum(requested.values()),
        "callback_occurrences": sum(callbacks.values()),
        "exact_signature_candidates": matched,
        "requests_without_exact_candidate": sum(requested.values()) - matched,
        "callbacks_without_exact_candidate": sum(callbacks.values()) - matched,
        "execution_success": "unknown",
        "limits": "Signature matching omits player mapping and options; transformed, consumed, duplicate and generated commands require separate review.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("commands", "events", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result = compare(rows(args.commands), rows(args.events))
    args.out.write_text(json.dumps(result, indent=2) + "\n")
