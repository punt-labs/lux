# Set Up Lux Over Tailscale

**A** is the desktop running the Lux Display. **B** is the machine running
your agents, the Lux Hub, and optionally the terminal service. Tailscale
gives the machines private network reachability. Lux enrollment is separate:
it authorizes B's Hub to connect directly to A over mutual TLS.

Both paths below use **unreleased `main`**. Use matching source builds on
disposable hosts. The pinned published installer does not ship `lux-trust`;
if you already have SSH access and want to use the published release, use the
[SSH socket tunnel](setup-lan-ssh.md#published-ssh-socket-tunnel) with B's
tailnet address as the SSH destination.

## Prepare Both Hosts

1. Connect A and B to the tailnet. On A, find its Tailscale IPv4 address:

   ```bash
   tailscale ip -4
   ```

   In the examples below, replace `100.64.0.10` with that address.
2. Allow B to reach A on TCP **18444** during enrollment and the configured
   Display TLS port (**18443** by default) for the ongoing link. Check both
   tailnet access rules and A's firewall. No public port forwarding is needed.
3. Install matching source builds on both hosts, including `lux-trust`. See
   [source build prerequisites](setup-lan-ssh.md#unreleased-direct-mtls-enrollment).
   Start the Display on A. If it does not already use local trust, initialize
   it on A as the Display user:

   ```bash
   lux-trust local
   ```

## Path A: Tailscale With SSH

1. Confirm A can SSH to B as the user who runs the Hub, without an
   interactive login prompt. Use B's tailnet hostname or IP as the SSH
   destination. Put `lux-trust` on that user's SSH PATH or in `~/.local/bin`.
2. On A, start enrollment with A's Tailscale IP and B's SSH destination:

   ```bash
   lux-trust accept --host 100.64.0.10 --ssh user@machine-b
   ```

3. Approve B's Hub name and fingerprint on A. SSH runs enrollment on B; the
   ongoing Display connection runs directly over the tailnet.

## Path B: Tailscale With Console or AWS SSM

1. Open a shell on B using the machine's console or AWS Systems Manager
   Session Manager. Use the account and home directory that own the Lux Hub;
   a console or SSM session may start as a different user. Have the matching
   `lux-trust` executable available to that account.
2. On A, start enrollment without an SSH destination:

   ```bash
   lux-trust accept --host 100.64.0.10
   ```

3. Run the exact one-time invitation printed on A in the shell on B within
   five minutes. Leave the enrollment command running on A.
4. On A, approve B's Hub name and fingerprint. B then connects directly
   over Tailscale; the console or SSM session does not carry the Display
   traffic.

**Keep enrollment tokens out of screenshots, recordings, and shared logs.**
The invitation printed by the console path contains a token.

## Check Activation and Verify

Read the Hub and terminal activation report from enrollment: it appears on
A for the SSH path and on B for the console path. Lux restarts the Hub if
safe and leaves running terminal services alone. If activation was skipped
or failed, follow the reported recovery steps when safe, rather than
restarting the Hub unconditionally.

On B, check for a connected Display:

```bash
lux display link
```

From B, send a scene and confirm **Tailscale Check From B** appears on A:

```bash
lux scene show tailnet-check '{"title":"Tailscale Check From B","elements":[{"kind":"text","id":"check","content":"This scene reached the Display over Tailscale."}]}'
```
