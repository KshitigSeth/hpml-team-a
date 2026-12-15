# DATA-04 action contract — draft for review

## Timing and ordering

Simulation runs at 30 frames per second for the pinned engine. A GameFrame snapshot precedes that frame's main simulation update. For an original order at frame F, the raw contract joins the issuing player's team view at F−1. Record the actual frame and phase. This conservative alignment establishes causal precedence and does not establish the human's screen latency.

Preserve original packet order within each frame using packet_index then command_index. Keep requested recipients, raw parameters, options and pairwise grouping. Expanded rows from a packet retain their original index. Same-frame commands share the earlier snapshot. A sequential decoder may condition on earlier commands in that frame only after their position in the sequence. The command being predicted and later commands are excluded from its inputs.

## Chunk boundaries

Carry the last available snapshot for each match and view across chunks, together with pending commands and their packet order. Select the newest eligible snapshot strictly earlier than the action. For raw 30 Hz data require exactly F−1. For a sampled stream, use the latest retained earlier snapshot and record its age in frames. Reject missing raw frames, cross-match joins, and cross-perspective joins. At the first frame with no earlier observation, mark the order unpaired. A chunk boundary never resets history for a continuing match.

## Sampled observations and wait labels

Draft sampling grid starts at frame 0 and repeats every 15 frames at 2 Hz or 6 frames at 5 Hz. Age is F minus the selected observation frame. An order exactly on a grid boundary uses the preceding grid snapshot. A sampled join requires an intact source interval. Treat each grid decision at t as predicting the ordered requests in (t, t+stride]. Keep multiple requests as a sequence.

A wait label is eligible only for a complete, observed interval with a known player and audited coverage of every action family relevant to the label, no requests and no unknown gameplay messages. Missing frames, unsupported messages, an incomplete terminal interval or uncertain coverage make the interval ineligible. Order-only decoding cannot establish general gameplay waits. Record eligibility separately from the label. A covered empty interval can be labeled wait only within the declared action vocabulary.

## Requested and executed

The replay packet describes a requested order. Acceptance, modification, consumption and execution require engine evidence with explicit provenance. Team D should review the mapping on representative traces. Unknown execution outcomes remain unknown.

## Review and coverage

The companion fixtures specify synthetic expected outputs at both rates and across chunk boundaries. Require all fixture cases to pass, zero future joins, preserved packet ordering, and explicit reasons for every unpaired or ineligible record. These are proposed acceptance thresholds. Broader release thresholds for unsupported families, missing joins and stale references need agreement after measuring the corpus.
