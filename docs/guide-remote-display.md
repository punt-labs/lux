# Remote Display Setup

Show what agents on a remote machine draw in the Lux window on the machine in
front of you, over private mutual TLS or through an SSH tunnel.

## When you need this

You sit at machine A (with a screen) and SSH to machine B (a headless server,
cloud VM, or second workstation). You run Claude Code on B. When an agent on B
shows a scene, you want to see it in the Lux window on A.

## What runs where

| Machine | Runs | Does not run |
|---|---|---|
| A (screen) | The window, `luxd-display` | — |
| B (agents) | The background service, `luxd` | The window |

Agents on B talk to `luxd` on B, as they always do. `luxd` on B reaches the
window on A through a Unix socket that SSH forwards from A to B. Clicks travel
back the same way.

`luxd` looks for the window's socket at `$XDG_RUNTIME_DIR/lux/display.sock`,
or at `/tmp/lux-$USER/display.sock` when `XDG_RUNTIME_DIR` is not set.
`LUX_SOCKET`, when set, names the socket instead. The tunnel puts A's socket at
that path on B.

Terminals that B's `luxd` offers work the same way. `luxd` opens a second
connection to the same socket for terminal bytes, so the one forward carries both
and needs no other. Each `luxd` talks to its own machine's `luxd-pty`.

| Hop | Carried by |
|---|---|
| A's `luxd` to A's window | Unix socket on A |
| B's `luxd` to A's window, scenes and terminals | Unix socket that **SSH** forwards |
| Each `luxd` to its own `luxd-pty` | Unix socket on that machine |

For an SSH-free setup, use the [private mutual TLS options](../README.md#connect-a-hub-to-a-display-on-a-private-network)
instead of forwarding the socket. Both scenes and terminal traffic use the
private listener. The steps below describe the SSH alternative. Update the
Display and every Hub together: they must speak the same protocol version.
Use the matching terminal service as well so new sessions report their age.

## On machine A (screen)

**1. Install Lux and start the window:**

```bash
lux display install
lux display start
```

**2. Find the window's socket path:**

```bash
lux display status
```

The last line names the socket, for example
`/tmp/lux-alice/display.sock` on macOS or `/run/user/1000/lux/display.sock`
on Linux.

## On machine B (agents)

**1. Install Lux and its background service, without a window:**

```bash
lux hub install
lux display uninstall
```

B must not run its own window. A window on B holds the same socket path the
tunnel needs, so the tunnel cannot open while it runs.

**2. Find where `luxd` will look for the window:**

```bash
lux display status
```

The last line names the path, for example
`/run/user/1000/lux/display.sock`. Create its directory if it is missing,
private to you:

```bash
mkdir -p -m 700 /run/user/1000/lux
```

## Open the tunnel

From machine A, forward A's socket to B's path:

```bash
ssh -o ExitOnForwardFailure=yes \
    -R /run/user/1000/lux/display.sock:/tmp/lux-alice/display.sock \
    machine-B
```

The first path is the one on B; the second is the one on A. Replace both with
what `lux display status` printed on each machine.

Then, on B, restart the background service so it connects:

```bash
lux hub restart
```

## Test

On B:

```bash
lux display link
lux scene show hello '{"elements":[{"kind":"text","id":"msg","content":"hello from B"}]}'
```

`lux display link` prints a line starting `display:link:connected`,
`lux scene show` prints `shown:hello`, and the text appears in the window on
A.

## Persistent tunnel (optional)

Add to `~/.ssh/config` on machine A:

```text
Host machine-B
  HostName machine-B.example.com
  RemoteForward /run/user/1000/lux/display.sock /tmp/lux-alice/display.sock
  ExitOnForwardFailure yes
```

Every `ssh machine-B` then opens the tunnel. For a tunnel that reconnects on
its own, use `autossh`:

```bash
autossh -M 0 -f -N machine-B
```

## Troubleshooting

**`Error: remote port forwarding failed`:** something already exists at B's
path. On B, first check for a window process:

```bash
pgrep -l luxd-display
```

- It prints a process: B is running its own window. Run `lux display stop`
  and `lux display uninstall` on B, reconnect, and run `lux hub restart`.
- It prints nothing, and `lux display status` says `display running`: another
  SSH connection to B still holds the path. Close it
  (`ssh -O exit machine-B` for a shared connection, or end that session or
  `autossh`) and reconnect.
- It prints nothing, and `lux display status` says `Display not running`: the
  file is left over from a closed tunnel. Move it away, for example
  `mv /run/user/1000/lux/display.sock ~/stale-display.sock`, and reconnect.

sshd can replace a leftover file by itself if B's `/etc/ssh/sshd_config` has
`StreamLocalBindUnlink yes`. Only use it when no window ever runs on B: sshd
also replaces a live window's socket, with no error, and `luxd` stays
attached to B's window.

**The tunnel opens but nothing appears on A:** `luxd` connected before the
tunnel opened, or to a window on B. Run `lux hub restart` on B, then
`lux display link`.

**`lux display link` says not connected:** check the window on A with
`lux display status`, then confirm the socket exists on B with
`ls -l /run/user/1000/lux/display.sock`.

**`luxd is not running`:** the background service on B is stopped. Run
`lux hub start`, or `lux hub install` if it was never registered.

## Security

The socket is created on B with your user's permissions, and SSH encrypts
everything between the machines. No port is opened on either machine.
