# Architecture Decision Records: Lux terminal

These ADRs record the decisions behind Lux's terminal: a libghostty-vt screen
in the Display, fed by a separate `luxd-pty` service that owns the shells.
Lux's other settled decisions live in [`DESIGN.md`](../../DESIGN.md) as
`DES-NNN` entries; DES-106 governs the daemon's sessions.

The Display connects to the local Hub's terminal relay, which forwards terminal
bytes and input to and from `luxd-pty`'s local Unix socket without reading them.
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
| [0004](0004-input-through-ghostty-encoders.md) | Turn all input into bytes with Ghostty's encoders | SHIPPED |
| [0005](0005-cell-geometry-from-glyph-advance.md) | Measure the cell from the glyph advance, not `calc_text_size` | SHIPPED; font and zoom amended by ADR-0012 |
| [0006](0006-terminal-element-and-sessions.md) | A `terminal` element names a session; the Display pumps sessions each frame | PARTLY SUPERSEDED by ADR-0007 (session lifetime) and DES-106 |
| [0007](0007-independent-terminal-owner-and-replicas.md) | Independent owner, replaceable replicas, credit/reset and lifecycle | PARTLY SUPERSEDED by ADR-0008 (start policy) and PL-2662/PL-2663 (stream route) |
| [0008](0008-machine-enabled-terminal-menu-launcher.md) | Machine-installed owner registers the New terminal launcher, like voxd | SHIPPED |
| [0009](0009-terminal-theme.md) | Programs in a terminal are told which theme it wears | SHIPPED |
| [0010](0010-rooms-and-terminal-names.md) | Frames live in numbered Rooms; terminal names come from the program unless you set one | ACCEPTED |
| [0011](0011-terminals-survive-an-upgrade.md) | Terminals stay open when Lux is upgraded: the owner replaces its own code in place | ACCEPTED |
| [0012](0012-bundled-jetbrains-mono-sized-in-points.md) | Bundle JetBrains Mono in four faces; state text sizes in points | ACCEPTED; the choice of face and size amended by ADR-0014 |
| [0014](0014-terminal-font-choice.md) | The user chooses the terminal's font and size under Lux > Fonts | ACCEPTED |

Statuses use the same set as `DESIGN.md`: ACCEPTED, SHIPPED, PROPOSED,
SUPERSEDED, PARTLY SUPERSEDED and OBSOLETE. The
status index for the `DES-NNN` series is at the top of
[`DESIGN.md`](../../DESIGN.md#status-index).

Each record has Context, Decision, Consequences and Alternatives.
