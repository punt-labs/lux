# Architecture Decision Records: Lux terminal

These ADRs record the decisions behind Lux's terminal: a libghostty-vt screen
in the Display, fed by a separate `luxd-pty` service that owns the shells.
Lux's other settled decisions live in [`DESIGN.md`](../../DESIGN.md) as
`DES-NNN` entries; DES-106 governs the daemon's sessions and
[ADR-0015](0015-terminal-ownership-and-delivery.md) records the current
ownership and delivery decisions.

Each Hub opens a terminal connection to the Display and forwards the stream
without interpreting terminal bytes, to and from its own `luxd-pty`.
The Hub also stores and replicates the scenes that name the sessions.

The code is in `src/punt_lux/display/terminal/` (the Display's replicas and
painting), `src/punt_lux/terminal/` (the native binding and the connection),
`src/punt_lux/pty/` (the daemon and its menu helper) and
`packages/punt-lux-client/src/punt_lux/wire/stream/` (the wire).
What a polished product still needs is in
[`../terminal-known-limitations.md`](../terminal-known-limitations.md). How to
use the terminal is in [the user guide](../user-guide.md#terminals).

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](0001-terminal-engine-libghostty-vt.md) | Use libghostty-vt as the terminal engine, not pyte | SHIPPED |
| [0002](0002-python-binding-pyghostty.md) | Bind it with pyghostty, pinned exactly, behind one module | SHIPPED |
| [0003](0003-bulk-row-decode.md) | Rebuild only dirty rows; decode each row in bulk with numpy | SHIPPED |
| [0004](0004-input-through-ghostty-encoders.md) | Turn input into bytes with Ghostty's encoders | SHIPPED; see DES-153, DES-171, DES-175 and DES-178 for clipboard, input pause, key order and link gestures |
| [0005](0005-cell-geometry-from-glyph-advance.md) | Measure the cell from the glyph advance, not `calc_text_size` | SHIPPED; font and zoom amended by ADR-0012, user font choice by ADR-0014 |
| [0006](0006-terminal-element-and-sessions.md) | A `terminal` element names a session; the Display pumps sessions each frame | PARTLY SUPERSEDED by ADR-0007 (ownership), DES-106 (create versus attach) and ADR-0015 (current stream) |
| [0007](0007-independent-terminal-owner-and-replicas.md) | Independent owner, replaceable replicas, credit/reset and lifecycle | PARTLY SUPERSEDED by ADR-0008 (explicit installation) and DES-164 / ADR-0015 (owning-Hub stream) |
| [0008](0008-machine-enabled-terminal-menu-launcher.md) | Machine-installed owner registers the New terminal launcher, like voxd | SHIPPED; menu amended by DES-133 and DES-139, restart by ADR-0011 |
| [0009](0009-terminal-theme.md) | Programs in a terminal are told which theme it wears | SHIPPED; route amended by DES-164 / ADR-0015, wire version by ADR-0010, and daemon restart by ADR-0011 |
| [0010](0010-rooms-and-terminal-names.md) | Frames live in numbered Rooms; terminal names come from the program unless you set one | ACCEPTED; see DES-144–147 for local Rooms and ADR-0011 for restart after the initial rollout |
| [0011](0011-terminals-survive-an-upgrade.md) | Terminals stay open when Lux is upgraded: the owner replaces its own code in place | SHIPPED; see DES-166 and the [Hub-restart checkpoint test](../../tests/pty/test_hub_restart_terminal_live.py) for recovery across a Hub restart |
| [0012](0012-bundled-jetbrains-mono-sized-in-points.md) | Bundle JetBrains Mono in four faces; state text sizes in points | SHIPPED; ADR-0014 makes JetBrains Mono and its size the defaults rather than the only option |
| [0014](0014-terminal-font-choice.md) | The user chooses the terminal's font and size under Lux > Fonts | SHIPPED; amends ADR-0012's fixed face and size |
| [0015](0015-terminal-ownership-and-delivery.md) | The daemon owns shells and scrollback; their traffic goes through the owning Hub | ACCEPTED; cross-Hub ordering is a future requirement |

ADR-0013 is unused.

Statuses use the same set as `DESIGN.md`: ACCEPTED, SHIPPED, PROPOSED,
SUPERSEDED, PARTLY SUPERSEDED and OBSOLETE. The
status index for the `DES-NNN` series is at the top of
[`DESIGN.md`](../../DESIGN.md#status-index).

Each record has Context, Decision, Consequences and Alternatives.
