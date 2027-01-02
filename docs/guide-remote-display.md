# Remote Display Setup

Show what agents on a remote machine draw in the Lux window on the machine in
front of you, over a direct encrypted link or through an SSH tunnel.

- [LAN With SSH](setup-lan-ssh.md) covers the published SSH socket tunnel
  and direct enrollment from matching source builds.
- [Tailscale With SSH or Console](setup-tailscale.md) covers private
  networking and both SSH and console enrollment.

Use the [SSH socket tunnel](#ssh-tunnel) with the published installer.
The [direct mTLS link](#direct-link), including `lux-trust` enrollment,
requires matching unreleased builds from `main`.

## When you need this

You sit at machine A (with a screen) and SSH to machine B (a headless server,
cloud VM, or second workstation). You run Claude Code on B. When an agent on B
shows a scene, you want to see it in the Lux window on A.

## What runs where

| Machine | Runs | Does not run |
|---|---|---|
| A (screen) | The window, `luxd-display` | — |
| B (agents) | The background service, `luxd-hub`, and optionally `luxd-pty` | The window |

Agents on B talk to their local Hub. The Hub on B reaches the
window on A in one of two ways. Clicks travel back the same way.

| Way | Use it when |
|---|---|
| [Direct link](#direct-link) (unreleased mutual TLS) | B can reach A's address: the same home or office network, or a VPN |
| [SSH tunnel](#ssh-tunnel) (published) | A can SSH to B, even when B cannot reach A's address |

The direct link needs certificates once, then reconnects by itself. The tunnel needs
no certificates, but B's windows go when it drops.

Update the window and every `luxd` together: they must speak the same protocol
version. Terminals that B's `luxd` offers use the same way as its windows, over a
second connection. Each `luxd` talks to its own machine's `luxd-pty`.

## Direct link

The window on A listens on one private address, and only a `luxd` holding a
certificate you signed can connect. The examples use `192.168.1.20` for A's
address and port `18443`. Give A a fixed address in your router.

### Pair a Hub you can already reach over SSH

With matching Lux versions and `lux-trust` installed on both machines, run
this on the Display machine (A). If A has no local trust yet, run
`lux-trust local` there first.

```bash
lux-trust accept --host 192.168.1.20 --ssh user@machine-b
```

Use an SSH destination or alias that already works noninteractively. If
`lux-trust` isn't on that user's remote command path or in `~/.local/bin`, pass
`--remote-bin /path/to/lux-trust`. Make sure B can reach A on the one-time
enrollment port (`18444` by default) and on the Display TLS port.

For a clean host with SSH already working, install and pair from A in one command:

```bash
lux-trust accept --host 192.168.1.20 --ssh user@machine-b --install --installer /path/to/matching-install.sh
```

For development builds, `--installer` must name a trusted, matching script
(an HTTPS URL or a file on A). On a released build, omit it to use the
installer from the matching release tag. The script runs on B with the SSH
user's permissions, without installing a Display or agent plugins. It reuses
an existing `lux-trust`; if only `lux` is installed, upgrade explicitly before
pairing.

Approve the Hub name and fingerprint once on A. The CA key stays on A and the
Hub generates its own key on B. The system SSH client (`/usr/bin/ssh`) runs the
enrollment command and sends the one-time token on encrypted standard input,
not in the command line. Lux connects directly over mutual TLS. Enrollment
restarts the Hub only if safe and installs the terminal service if needed
and safe. Check the service report. If activation was skipped or failed,
follow the reported recovery steps only when safe. For pairing without SSH,
see the [console or AWS SSM path](setup-tailscale.md#path-b-tailscale-with-console-or-aws-ssm).

### Set up certificates manually

**1. On A, make a certificate authority and the window's certificate:**

```bash
mkdir -p -m 700 ~/.punt-labs/lux/direct
cd ~/.punt-labs/lux/direct
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
    -days 365 -subj "/CN=Lux link CA" \
    -addext keyUsage=critical,keyCertSign,cRLSign -keyout ca.key -out ca.pem
openssl req -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
    -subj "/CN=lux display" -keyout display.key -out display.csr
cat > display.ext <<'END'
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
authorityKeyIdentifier=keyid
subjectKeyIdentifier=hash
extendedKeyUsage=serverAuth
subjectAltName=IP:192.168.1.20
END
openssl x509 -req -in display.csr -CA ca.pem -CAkey ca.key -CAcreateserial \
    -days 364 -extfile display.ext -out display.pem
```

`ca.key` never leaves A. Whoever holds it can connect to your window.

**2. On B, make a key and a request:**

```bash
mkdir -p -m 700 ~/.punt-labs/lux/direct
cd ~/.punt-labs/lux/direct
openssl req -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes \
    -subj "/CN=lux hub" -keyout hub.key -out hub.csr
lux display link
```

The last command prints `hub=<name>:<number>`. The certificate must carry exactly
that name.

**3. Copy `hub.csr` to that folder on A and sign it**, with B's name in the last line
of `hub.ext`:

```bash
cat > hub.ext <<'END'
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
authorityKeyIdentifier=keyid
subjectKeyIdentifier=hash
extendedKeyUsage=clientAuth
subjectAltName=DNS:machine-B.example.com
END
openssl x509 -req -in hub.csr -CA ca.pem -CAkey ca.key -CAcreateserial \
    -days 364 -extfile hub.ext -out hub.pem
```

Copy `hub.pem` and `ca.pem` back to the folder on B. Never copy a `.key` file.

**4. Tell the window on A.** On Linux, run `systemctl --user edit luxd-display` and
add:

```ini
[Service]
Environment=LUX_DISPLAY_TLS_HOST=192.168.1.20
Environment=LUX_DISPLAY_TLS_PORT=18443
Environment=LUX_DISPLAY_TLS_CA=%h/.punt-labs/lux/direct/ca.pem
Environment=LUX_DISPLAY_TLS_CERT=%h/.punt-labs/lux/direct/display.pem
Environment=LUX_DISPLAY_TLS_KEY=%h/.punt-labs/lux/direct/display.key
```

Then run `lux display restart`. These settings stay through a Lux upgrade.

**5. Tell `luxd` on B.** Run `systemctl --user edit luxd-hub` and add the same five
lines, with A's address again as the host, and `hub.pem` and `hub.key` as the
certificate and key. Then run `lux hub restart`.

B's windows now open on A, and `lux display link` on B reports
`connected_idle` or `connected_active`. If either
machine goes away without warning, the other notices within about 35 seconds and
the link comes back by itself. A shorter pause, such as weak Wi-Fi, can delay
updates without breaking the link. Clicks held during the pause can expire.

On macOS, the installed services read trust set up through enrollment. For
manual certificates, pass the same values to `lux display serve` or `luxd-hub`
as environment variables, or use the tunnel.

**If it does not connect,** read `~/.punt-labs/lux/logs/lux.log` on both machines:

| You see | Do this |
|---|---|
| `luxd-display` on A or `luxd` on B does not start | A setting is missing or refused. `journalctl --user -u luxd-display -n 20` on A, or `-u luxd-hub` on B, names it |
| A says it `cannot listen on` the address `yet` | A does not have that address now, or another program holds the port. Lux works on A meanwhile and keeps trying |
| A warns that it listens on loopback | The host resolves to `127.0.0.1`. Use A's network address |
| `is open to other users; run: chmod 600` | In the same journal: run that command, then start again |
| B says the display `refused this Hub's connection` | `hub.pem` was not signed by the `ca.pem` on A, or it has expired |
| B says the display `keeps closing right after this Hub connects` | The name in `hub.ext` must equal the one `lux display link` prints on B. A's log shows both names. Sign again, then run `lux hub restart` on B |
| B reports that A's certificate failed to verify | `display.ext` must hold the address B uses, and `ca.pem` must be the same on both |
| B times out | A's firewall must allow the port from B |

## Share Rooms between enrolled Hubs

Room sharing starts off. Turning it on allows every participating Hub to
store every Room's notes in that layout, including history. Only enable it
on machines you trust to enforce Room membership for their own clients.

Start the enrolled Hub and use its local CLI. The Hub must use a mutually
authenticated TLS connection to the Display, even on the Display machine.
Use a Hub certificate with both client and server authentication usages.
The manual client-only certificate above needs reissuing before sharing.

Read `layout_id` from `~/.punt-labs/lux/rooms.json` on the Display machine.
Use the same ID on every participating Hub. Give each Hub its own private
IP address and port combination. For example, on the Hub at `192.168.1.21`:

```bash
lux hub mesh on --layout YOUR_LAYOUT_ID --host 192.168.1.21 --port 18444
lux hub mesh status
lux hub mesh off
```

Use a distinct port and state directory for each Hub on one machine.
Loopback addresses work only for peers on that machine. A private address
must be reachable from the other participating machines. The Display
introduces Hubs; it never carries the shared notes. Status reports the
saved choice and last trusted roster, independently of peer reachability.

The Hub remembers your choice across restarts. You can turn sharing off
with the Display closed. Other Hubs learn the withdrawal when they next
receive the updated roster. Copies already shared remain on those machines.
If the Hub warns that a restart may restore the previous choice, keep it
running, restore write access to `~/.punt-labs/lux`, and check status
again. The Hub retries saving automatically.

## SSH tunnel

`luxd` on B reaches A's window through a Unix socket that SSH forwards from A to B.

`luxd` looks for the window's socket at `$XDG_RUNTIME_DIR/lux/display.sock`,
or at `/tmp/lux-$USER/display.sock` when `XDG_RUNTIME_DIR` is not set.
`LUX_SOCKET`, when set, names the socket instead. The tunnel puts A's socket at
that path on B.

The one forward carries B's windows and its terminals. It needs no extra
Lux TCP listener beyond the SSH connection.

| Hop | Carried by |
|---|---|
| A's `luxd` to A's window | Unix socket on A |
| B's `luxd` to A's window, scenes and terminals | Unix socket that **SSH** forwards |
| Each `luxd` to its own `luxd-pty` | Unix socket on that machine |

### On machine A (screen)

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

### On machine B (agents)

**1. Install Lux and its background service without a window.** Use
`--no-display` on B as in the [published tunnel guide](setup-lan-ssh.md#published-ssh-socket-tunnel).
If B already has a Lux Display registration, remove it before forwarding:

```bash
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

### Open the tunnel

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

### Test

On B:

```bash
lux display link
lux scene show hello '{"elements":[{"kind":"text","id":"msg","content":"hello from B"}]}'
```

`lux display link` prints a line starting `display:link:connected`,
`lux scene show` prints `shown:hello`, and the text appears in the window on
A.

### Persistent tunnel (optional)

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

### Troubleshooting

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

**Direct link.** Both ends prove who they are with certificates you signed, and
everything between them is encrypted with TLS 1.3. A opens one port, on a private
address only. A stolen `hub.key` lets its holder act as B until you make a new
authority and sign new certificates.

**SSH tunnel.** The socket is created on B with your user's permissions, and SSH
encrypts everything between the machines. No port is opened on either machine.
