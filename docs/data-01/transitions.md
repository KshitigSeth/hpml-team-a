# Five annotated gameplay transitions

Source: validated `full-a` capture of replay `d2b6b16a453a0b1db4c263d5aa0bc683`. Full-b reproduces the same state/command records exactly. JSON excerpts preserve exact values; numbers in this narrative are rounded for readability. Each excerpt names its selected unit IDs and counts omitted units, so absence from an excerpt is interpreted only for those IDs.

All observations use GameFrame before that frame's main simulation update. A request at F uses the observation at F-1. These examples describe observable outcomes; a preceding request is not automatically their cause. Full original packets and expanded commands are retained together.

## 1. Construction: a requested building appears and completes

[Machine-readable evidence](../../evidence/data-01/transitions/construction.json).

Player/team 1 requests construction of definition 405 at frame **5**, packet **897**, command index 0. Recipient 24502 receives parameters `[2592, 244.6579, 3664, 0]` with options 32. The paired input is frame **4** and includes the recipient's earlier state/queue.

New unit **25562** is absent at frame 105 and first appears in this team's exported view at frame **106**, at the requested horizontal location `[2592, 3664]`, with build progress **0.00534759**. Its progress rises from **0.99465328** at frame 291 to **1.0** at frame **292**; health reaches its maximum 275. The small difference between requested Y and observed Y is preserved as a measured placement-height difference; its exact cause was not investigated. The association uses type and horizontal position.

This connects the requested type/location to an actual construction sequence. The first exported appearance is not an engine-side birth timestamp, and type/location association is not a general proof that every build request executes.

## 2. Group movement: preserve the original recipient set

[Machine-readable evidence](../../evidence/data-01/transitions/group_movement.json).

Player/team 1 issues MOVE at frame **6856**, packet **12185**, command index 0, to units **6272, 29754 and 26694**, with location `[1695.1227, 245.1904, 1635.2570]` and options 16. The paired input is frame **6855**. This is one recorded command applying to three requested recipients, not three independent human decisions.

All three units change position by frame **6886** and retain positive health 90:

| Unit | Earlier X/Z, frame 6855 | Subsequent X/Z, frame 6886 |
|---|---|---|
| 6272 | 1767.2 / 2438.4 | 1707.9 / 2316.5 |
| 29754 | 2005.7 / 2493.6 | 1948.2 / 2347.2 |
| 26694 | 1972.7 / 2437.5 | 1917.7 / 2289.7 |

Intermediate and adjacent frames are included. They show movement; they do not establish that units have reached the destination or fully explain formation/path rewriting.

## 3. Combat: distinguish the order from the damage

[Machine-readable evidence](../../evidence/data-01/transitions/combat.json).

Player/team 0 requests ATTACK at frame **5788**, packet **10253**, command index 0, with recipients **1568, 14264 and 12056**, target unit **8025**, and options 16. Frame **5787** supplies the earlier player observation. The excerpts include the recipients and requested target where present.

Unit **1568** has health **280** at frame 5843, **266.1120** at **5844**, then **252.1127** at 5845. Its construction progress is already 1. This is an inspectable damage transition after the attack request.

The request is context. These fields do not identify which attacker caused the loss, nor prove that this particular order caused the encounter. Callback presence alone would not establish command acceptance.

## 4. Death: the fatal event precedes removal

[Machine-readable evidence](../../evidence/data-01/transitions/death.json).

The same team-0 unit **1568** has health **11.0743** in the frame-5901 pre-update snapshot. A separate, privileged **UnitDestroyed callback at frame 5901** confirms its death. Frame **5902** shows health **-5.6795**.

The unit remains in the exported list through frame **5940** and disappears at **5941**, forty frames after the callback. The raw callback is included as `audit_events`; it is not added to player observations. The earlier attack request and frame-5787 input are retained as context.

This explains an important lifecycle ambiguity: membership in `GetAllUnits()` is insufficient to establish that a unit remains alive or can accept orders. Death animation/cleanup and death are distinct events. Conversely, disappearance from an enemy view alone is insufficient evidence of death.

## 5. Visibility: disappearance without death

[Machine-readable evidence](../../evidence/data-01/transitions/visibility.json).

Enemy unit **24502**, owned by team 1, is absent from team 0's view at frame **5667**, present with LOS at **5668**, and absent again at **5762** after being visible at 5761.

The owner's original request is also retained: at frame **5576**, packet **9862**, player/team 1 asks unit 24502 to build definition 398 at `[1504, 245.5187, 2384, 2]`. Its earlier input is **team 1's frame 5575**. This request and the owner's input are privileged context for this example; the observing player remains team 0, and no causal link to the LOS change is asserted.

The owner's separate view shows the same unit before entry and after exit, with health **3700**. The owner-view excerpts are marked `auditOnly: true`; they corroborate that the unit still exists and are not part of team 0's input. No player order is invented as the cause of this visibility transition.

This demonstrates the current LOS filter. It does not validate radar-only contacts or remembered positions: those are omitted by the current schema and require DATA-03's controlled tests.
