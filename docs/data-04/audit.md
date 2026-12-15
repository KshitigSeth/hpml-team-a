# DATA-04 audit and handoff

## Evidence and scope

The pinned Recoil 2026.07.04 parser handles COMMAND, AICOMMAND,
AICOMMAND_TRACKED and AICOMMANDS. SELECT supplies the ordered recipient
selection for COMMAND. Pairwise batches apply only the first min(units,
commands) entries. Expanded rows retain packet and command indices. Raw
packets and options must be retained for any future interpretation.

LUAMSG, CCOMMAND, sharing and team actions, and other gameplay messages
require separate semantic decoding. The AI-named packet types can carry
ordinary UI requests. Message counts alone do not determine human intent.
Treat unsupported gameplay messages as unknown. The parser's packet-type
histograms include all frames, while its command totals through GameOver
use a different boundary. Keep these denominators separate.

The existing four-replay command-only sample reports 10,557 order packets
and 24,986 expanded records through first GameOver. The frozen full-match
DATA-01 audit reports 860 packets and 2,802 records for its match. Those
figures come from the published decoder evidence. Full packet-family
histograms and command-specific target lifetime checks still need the
original decoded streams for a comprehensive audit.

## Measured trace results

The seven distinct requests in trace-commands.jsonl come from the pinned
DATA-01 examples and transition records. The raw full-a capture was scanned
locally. All seven have a predecessor at 30, 5 and 2 Hz. All eleven requested
recipient occurrences are present as own units at F−1. At each sampled rate,
ten are present and one is absent from the earlier observation. The latter
is a newly observed recipient in the frame-1445 example. Do not infer engine
birth from first appearance alone.

The reviewed unit-target example has its target present at F−1. Other target
forms remain unreviewed. Observed intervals and possible gaps appear in
lifetime-audit.json. Visibility intervals cannot establish exact birth,
destruction or identity reuse. Use synced lifecycle evidence for those claims.

The join audit records actual age histograms in frames. The sampled join
uses the latest grid frame strictly before the request. A sampled policy
may therefore lack a recipient that exists in the raw predecessor. Preserve
that request and record the missing pointer instead of silently relabeling it.

## Reproduce

Supply the full-a state capture and the matching startscript from DATA-01.
The trace inputs and outputs are under evidence/data-04.

    python3 scripts/audit_data04.py --states STATES --commands evidence/data-04/trace-commands.jsonl --startscript STARTSCRIPT --out /tmp/data04-joins.json
    python3 scripts/audit_data04_lifetimes.py --states STATES --commands evidence/data-04/trace-commands.jsonl --startscript STARTSCRIPT --targets evidence/data-04/reviewed-targets.json --out /tmp/data04-lifetimes.json
    python3 tests/data-04/check_contract.py

## Review with Team D

Requested packets, per-unit callbacks, queue changes and completed outcomes
have different meanings. DATA-01 records 36 original requests in the first
minute and 40 callbacks, including generated defaults and consumed settings.
The observed counts cannot be used as a one-to-one success label. Team D
should review acceptance, consumption, mutation and execution against
engine evidence for each supported family. Unverified outcomes remain unknown.

Proposed release gates are zero future joins, zero cross-view joins, exact
packet order and complete accounting of every supported request. Report
unmatched reasons and sampled pointer retention by family and rate. Require
100% fixture agreement. Wait labels require explicit interval coverage for
the declared vocabulary. Establish tolerated unmatched and unsupported
rates after measuring the complete corpus with the consuming teams.

## Acceptance status

The timing contract, golden fixtures and bounded trace audits are ready for
review. Comprehensive raw packet coverage, engine lifecycle verification
and Team D review remain open. The seven traces are a convenience sample.
The synthetic wait fixtures test eligibility logic and establish no empirical
wait-label coverage. Record reviewer decisions in issue #4 before closure.

## Follow-up checks

The DATA-01 destruction trace records a synced destruction callback for
unit 1568 at frame 5901. The captured row persists through frame 5940,
with nonpositive health from frame 5902. Presence in the exported unit
list alone is therefore insufficient for a live-recipient check. See
destruction-check.json. The callback establishes a destruction event,
with the recorded phase retained in the source trace.

Additional tools count packet families from the original pinned replay
and compare request occurrences with diagnostic callbacks. Both have
passed synthetic boundary and multiplicity tests. The original replay
and full callback stream were unavailable on this machine, so these
tools have yet to run on the complete match.

    python3 scripts/parse_bar_demo.py REPLAY.sdfz --out /tmp/data04-decoded
    python3 scripts/audit_data04_packets.py REPLAY.sdfz --decoded-summary /tmp/data04-decoded/summary.json --out /tmp/data04-packets.json
    python3 scripts/audit_data04_callbacks.py --commands /tmp/data04-decoded/commands.jsonl --events WIDGET_EVENTS.jsonl --out /tmp/data04-callbacks.json
    python3 -m unittest discover -s tests -p test_data04_audit.py -v

Use the matching replay and widget capture. Callback matches are candidates
only. Review timing, player mapping, options, game-generated commands and
consumed settings with Team D before assigning execution labels.

## Full-a verification

Restored the three published gzip files from upstream/team-a at
86b930c8af1d2267ae6a316b56f1c770ec8498cf. Verified original byte counts and
SHA-256 against the run manifest. The existing local state file has the
same SHA-256 as the published full-a capture. No engine replay was needed.

The ordered expansion of 860 packets exactly matches all 2,802 decoded
records. The packet families are 304 AICOMMAND, 384 COMMAND and 172
AICOMMANDS, including 147 pairwise packets. The complete-stream header
summary also reports 103 SELECT and 14,103 LUAMSG messages. The latter
count includes messages with different purposes and cannot certify waits.
The raw replay packet scanner was not rerun because the original binary
was unavailable locally. The published decoder summary supplies these
message counts.

Every request joined at all three rates. At 30 Hz, 2,887 of 2,888
recipient occurrences appeared in the issuing view at the predecessor
frame. At 5 Hz the count was 2,864, and at 2 Hz it was 2,845. These are
occurrences, including repeated IDs. The age histogram is in
full-a-summary.json. All 56 candidate unit-target requests had the target
present at the raw predecessor under the B02 single-parameter heuristic.
These observations do not establish liveness. Exact entity identity
through ID reuse and the meaning of unrecognized target forms remain
uncertain.

The callback comparison found 2,846 exact frame/unit/command/parameter
signature candidates from 2,888 requested unit occurrences and 3,309
callbacks. There were 42 requests and 463 callbacks without exact
candidates. These counts do not establish acceptance or execution.
Callback flags, options, player mapping and command transformations
require family-specific interpretation. Team D review remains pending.

Reproduce the summary after restoring full-a with scripts/restore_data01.py.
Use the full-a state, decoded commands, matching startscript, and widget
log with the audit scripts above. Generate candidate-targets.json using
the B02 unit-target command set {20,25,40,75,76,90,105,125,130}, one
integer parameter in [0,32000), keyed by packet_index:command_index.
Run audit_data04_lifetimes.py with this file as --targets. Save outputs
as join-audit.json, full-lifetime-audit.json and callback-audit.json
in the run directory containing decoded/. Then run

    python3 scripts/summarize_data04.py RUN_DIR --out full-a-summary.json

The summary records candidate target coverage and exact packet expansion.
No general wait labels are certified. Review the remaining semantic
coverage and execution interpretations with the owning teams.
