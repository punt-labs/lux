# Signer isolation: observed results

Provenance: PL-2605 follow-up to the
[same-account run](./pl-2605-local-signer-key-directory.md). Two runs on
2026-12-27 (lab clock), one Ubuntu 22.04 machine, Docker 29.10.0, Buzz relay
and CLI built unmodified from `block/buzz` `82f594193`. Throwaway keys and
inert messages only. No Lux code ran.

**Partial proof.** A caller in a container obtained signatures from a signer
outside it through the Buzz local credential provider protocol, and the key
directory was not present in the caller's filesystem. The signer was a lab
stand-in, not Buzz Desktop, and containment was not tested adversarially.

## Who holds what

| Party | Holds | Does not hold |
|-------|-------|---------------|
| Signer process, on the host | Both agents' private keys, in a `0700` directory (`0600` file) | Owner private keys (discarded after attestation) |
| Caller, in a container | A bearer token for one agent identity; the `buzz` binary | A mount of the key directory |
| Verifier | Pinned agent and owner public keys | Any private key of an agent or owner |
| Host accounts that can read as the signer's user, `root`, or control Docker | Access to the keys | Not separated by this design |

## Arrangement

The [provider protocol](https://github.com/block/buzz/blob/82f594193/docs/local-credential-provider.md)
serves only callers with the signer's user ID, so a second OS account cannot
be used. Its security notes name two options for keeping an agent away from
its owner's keys: sandbox it, or run it as a separate user holding its own
key. The lab applied the first to the agent's own key. Signer and caller shared a user ID and did not share a mount
or PID namespace:

```sh
docker run --rm --user "$(id -u):$(id -g)" --network host --read-only \
  --cap-drop ALL --security-opt no-new-privileges \
  -v "$BUZZ:/usr/local/bin/buzz:ro" -v /etc/ssl/certs:/etc/ssl/certs:ro \
  -e BUZZ_CREDENTIAL_PROVIDER -e BUZZ_RELAY_URL ubuntu:22.04 ...
```

The lab script also passed the channel ID and the key directory's path (for
the presence check). The stand-in implemented `describe`, `get_public_key`,
`auth_tag` and `sign_event` (kinds 9, 22242 and 27235 only), with expiring,
revocable tokens.

## Observed

| Check | Run 1 | Run 2 |
|-------|-------|-------|
| Key file readable from a host shell as the signer's user (baseline) | yes | yes |
| Key directory present inside the container | no | no |
| Signer processes visible inside / on host | 0 / 1 | 0 / 1 |
| Container effective capabilities / `NoNewPrivs` | none / 1 | none / 1 |
| Sends accepted, two agents with different owners | 47/50 | 46/50 |
| Read back: valid signature and pinned owner's attestation | 47/47 | 46/46 |
| `buzz messages send` time in the container, median / p95, ms (n=50, failures included) | 20 / 22 | 22 / 24 |
| Send with a 3-second token, before / after expiry | sent / refused | sent / refused |
| Send with a withdrawn token | refused | refused |
| Caller under user ID 2000 | refused; signer received 0 requests | refused; signer received 0 requests |

Sanitized output from run 2:

```text
700 ubuntu state
600 ubuntu state/agents.json
host shell, signer account: key file readable = yes
uid=1000
key directory present = no
signer processes visible = 0
accepted alpha 23/25
accepted beta 23/25
read_back=46 signature_ok=46 owner_ok=46
uid 2000: refused: ... the Buzz desktop that launched this agent is not reachable
signer requests received from it = 0
```

## Failed sends

All 3 failures in run 1 and all 4 in run 2 reported
`could not confirm the provider runs as this user; nothing was sent`. This is
the CLI's same-user check. The earlier same-account run also had sends stop
because the client could not confirm the signer. The cause was not determined.

## Limits

- The token is the authority. While it is valid, the caller can obtain any
  signature the signer's policy allows. Separation protects the long-term key,
  not against misuse of the token.
- The separation depends on whoever launches the container. A caller started
  outside it, as the signer's user, can read the key file.
- The container used the host network, so it could reach every loopback
  service on the machine, not only the signer and relay.
- Containment rests on the container configuration and the checks above. No
  escape, memory-access or other adversarial testing was done.
- Keys were stored unencrypted. Buzz Desktop, OS keychains, hardware keys,
  macOS, remote hosts, restarts and load were not tested.
- The verifier used the Buzz SDK with pinned public keys. The Biff and Ethos
  directory lookup was not repeated, and expiry and withdrawal were enforced
  by the signer, not by recipients.
