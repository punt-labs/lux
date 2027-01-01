# Set Up Lux on a LAN With SSH

**A** is the computer with your screen and the Lux Display. **B** is the
second computer, where your agents and optional terminal service run. Use
the same Lux build on A and B; don't mix published and source builds.

- **Published installer:** use the [SSH socket tunnel](#published-ssh-socket-tunnel).
- **Unreleased `main`:** try [direct mTLS enrollment](#unreleased-direct-mtls-enrollment)
  only on disposable hosts with matching source builds.

## Published SSH Socket Tunnel

1. On A, follow the [one-host setup](setup-one-host.md) to install Lux and open
   the Display. On B, use the same pinned installer with `--no-display` on
   installs and upgrades. To select Claude Code on B, for example:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/punt-labs/lux/2445fe36/install.sh | sh -s -- --plugins claude --no-display
   ```

   To install just the Hub and CLI on B, use this instead:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/punt-labs/lux/2445fe36/install.sh | sh -s -- --plugins none --no-display
   ```

   B must not run its own Display. If B already has one registered, stop
   using it and remove the registration **before** opening the tunnel:

   ```bash
   lux display uninstall
   ```

2. In separate shells on A and B, find the Display socket path on each:

   ```bash
   lux display status
   ```

   Use the socket path printed on each host. On B, create the parent
   directory if it is missing, with access only for your user. For example:

   ```bash
   mkdir -p -m 700 /run/user/1000/lux
   ```

3. From A, connect by SSH with a remote Unix-socket forward. Replace the SSH
   destination and both example paths. The first path is on **B**; the second
   is on **A**. Keep that SSH session open.

   ```bash
   ssh -o ExitOnForwardFailure=yes -R /run/user/1000/lux/display.sock:/tmp/lux-alice/display.sock user@machine-b
   ```

4. On B, [verify the link](#verify-from-b). If the Hub on B has not picked up
   the socket, restart it when safe and check again:

   ```bash
   lux hub restart
   ```

This uses the SSH listener on B and requires no extra Lux TCP listener. When
SSH closes, B loses its link to A. See the [remote Display reference](guide-remote-display.md#ssh-tunnel)
for persistent tunnels and troubleshooting.

## Unreleased Direct mTLS Enrollment

1. Before pairing, have matching builds from the same source revision on A
   and B, including `lux-trust`. The pinned published installer does not
   provide direct enrollment. See the [source setup](../CONTRIBUTING.md).
   From that checkout, build the trust tool:

   ```bash
   make go-build
   ```

   This puts `lux-trust` in `packages/lux-trust/dist/`. Use that binary with the
   matching Lux build. Start the Display on A and put `lux-trust` on PATH on
   A. On B, put it on the user's noninteractive SSH PATH or in
   `~/.local/bin`. B runs the Hub, not a Display. If B is a clean host, you can instead
   [install while pairing](#optional-install-during-pairing).

2. On A, if the Display does not already use local trust, initialize it:

   ```bash
   lux-trust local
   ```

3. Make sure A can SSH to B noninteractively and B can reach A's LAN IP on
   TCP **18444** for enrollment and the configured Display TLS port
   (**18443** by default) for the ongoing link.
   Restrict access to the intended hosts. On A, replace the example LAN
   address and SSH destination with yours:

   ```bash
   lux-trust accept --host 192.168.1.20 --ssh user@machine-b
   ```

   If B's executable is outside its SSH command path, supply
   `--remote-bin` with the path on B. Approve the Hub name and fingerprint on A.
   After pairing, Lux connects over mutual TLS without an SSH forward.

### Optional Install During Pairing

Enrollment does not install Lux by default. With SSH, you can explicitly
request `--install` for a clean host. For unreleased builds also supply
`--installer` with a trusted, matching script from a file on A or an HTTPS
URL. It runs on B as the SSH user, without a Display or agent plugins.
Replace the example address, destination, and installer path:

```bash
lux-trust accept --host 192.168.1.20 --ssh user@machine-b --install --installer /path/to/matching-install.sh
```

`--install` never upgrades an existing installation. If B has an older or
incomplete build, update it separately before enrolling.

### Check the Service Report

Enrollment restarts the Hub on B only if it can verify that it is safe, and
installs the terminal service if needed and safe. An already running terminal
service is left alone. Check the reported Hub and terminal status: don't
restart them if activation succeeded. If a service was skipped or activation
failed, follow the reported recovery steps only when it is safe to do so.

## Verify From B

Check that B reports a connected Display:

```bash
lux display link
```

Show a scene from B and confirm **LAN Check From B** appears on A:

```bash
lux scene show lan-check '{"title":"LAN Check From B","elements":[{"kind":"text","id":"check","content":"This scene was sent from machine B."}]}'
```
