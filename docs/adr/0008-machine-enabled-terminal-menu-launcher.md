# ADR-0008: Machine-installed owner registers the New terminal launcher

- **Status:** SHIPPED (`src/punt_lux/cli/terminal.py`).
- **Date:** 2026-11-18
- **Supersedes:** ADR-0007's demand-start policy. Native ownership, replicas,
  snapshots, credit and Display-independent program lifetime remain.
- **Requirement:** luxd-pty runs on chosen machines via install; the running
  daemon registers a menu item; clicking it launches a terminal, like voxd Music.

## Decision

`lux terminal install` installs and starts the local launchd/systemd service
through Lux's existing supervisor backend. `uninstall` stops held programs and
removes registration; `status` is read-only; `restart` explicitly ends the
owner's programs. (`enable` and `disable` remain as hidden, deprecated aliases
of `install` and `uninstall`.) These are local operator commands, not MCP/REST
authority and not remote-machine configuration. The installed executable must
include the `terminal` dependency.

Display connects to an available owner only. It does not start a daemon on
startup, on rendering a terminal element or after a failed connection. That
would defeat machine selection. A foreground owner remains an explicit debugging
path; it can use an isolated HOME/Hub/socket without supervisor registration.

The owner declares one app identity, `luxd-pty`, for its REST and persistent Hub
listen legs. After every handshake it registers callback `terminal`, label
`New terminal`, which appears in the Projects menu. Lease renewal/reconnect uses the existing public LuxClient listener
mechanism. No polling clicks, agent turn, hardcoded Display menu or Hub topology
change is introduced. Registration does not start a shell.

Each click sends the daemon a `new` request (DES-106), which starts another
shell. The helper shows each running session in its own scene and frame,
`terminal-<id>`, titled with the session's label, and clears the scene when the
daemon reports the session ended; it reconciles against the daemon's list after
every reconnect. A terminal manager UI remains separate scope. Hub/projection
failures are isolated from native PTY ownership.

## Native owner and helper lifetime

Hub I/O runs in an owned helper **process**, not a background thread in the
PTY owner. `forkpty` from a multithreaded process is deprecated and can deadlock;
adding a listener thread would undermine the process-lifetime work. The core
still executes all PTY/native work on its single owner loop.

The owner starts the helper with an argument vector and a new process session,
observes/reaps with existing WNOHANG ownership rules, and restarts an unexpected
exit with bounded retry. Spawn failure logs and retries instead of terminating
held shells. Helper shutdown is bounded and core cleanup is unconditional.

The helper watches `getppid()` against the actual spawning owner and exits on
reparenting. It does not test guessed PID-file age or signal an inferred owner.
A real parent-death regression covers owner loss before/after helper startup.

The menu-enabled owner stays up without sessions as a supervised app.
Explicit `--no-menu` uses the continuous empty-only 30-second idle exit. The
daemon safety model describes that headless branch; no liveness proof is
inferred from it for the supervised app/helper.

## Evidence and boundaries

- `tests/pty/test_z_menu_hub_live.py` runs a real Hub with an independent
  daemon: the `New terminal` entry registers with zero sessions.
  `tests/pty/test_terminal_menu.py` covers the callback and registration.
- Callback routing is tested below the OS hit-test; physical menu hit-testing
  is not.

The same listener and callback contracts serve Vox's music player
(`src/punt_vox/voxd/music_player/lux_subscription.py`, `lux_clients.py`, in the
vox repository).
