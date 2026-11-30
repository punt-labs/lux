# Architecture Decision Records: Lux terminal

These ADRs record the decisions behind Lux's terminal: a libghostty-vt screen
in the Display, fed by a separate `luxd-pty` service that owns the shells.
Lux's other settled decisions live in [`DESIGN.md`](../../DESIGN.md) as
`DES-NNN` entries; DES-106 governs the daemon's sessions.

The Display connects directly to `luxd-pty`'s local Unix socket. That is the
path terminal bytes and input take; the Hub stores and replicates the scenes
that name the sessions.

The code is in `src/punt_lux/display/terminal/` (the Display's replicas and
painting), `src/punt_lux/terminal/` (the native binding and the connection),
`src/punt_lux/pty/` (the daemon and its menu helper) and
`packages/punt-lux-client/src/punt_lux/wire/stream/` (the wire).
What a polished product still needs is in
[`../terminal-known-limitations.md`](../terminal-known-limitations.md). How to
use the terminal is in [the user guide](../user-guide.md#terminals).

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](0001-terminal-engine-libghostty-vt.md) | Use libghostty-vt as the terminal engine, not pyte | Accepted |
| [0002](0002-python-binding-pyghostty.md) | Bind it with pyghostty, pinned exactly, behind one module | Accepted |
| [0003](0003-bulk-row-decode.md) | Rebuild only dirty rows; decode each row in bulk with numpy | Accepted |
| [0004](0004-input-through-ghostty-encoders.md) | Turn all input into bytes with Ghostty's encoders | Accepted |
| [0005](0005-cell-geometry-from-glyph-advance.md) | Measure the cell from the glyph advance, not `calc_text_size` | Accepted |
| [0007](0007-independent-terminal-owner-and-replicas.md) | Independent owner, replaceable replicas, credit/reset and lifecycle | Accepted; start policy is ADR-0008 |
| [0008](0008-machine-enabled-terminal-menu-launcher.md) | Machine-installed owner registers the New terminal launcher, like voxd | Accepted |

Each record has Context, Decision, Consequences and Alternatives.
