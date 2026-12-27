# Trust, enrollment and authorization: spike findings

Status: five isolated experiments
([PL-2598](https://linear.app/punt-labs/issue/PL-2598)) and four bounded
follow-ups ([PL-2601](https://linear.app/punt-labs/issue/PL-2601)). Smallstep
and Buzz are candidates under evaluation, not ratified choices. See the
[spike index](./spikes.md) for the decision boundary.

## The question

Can a person enroll a service, introduce another person, and attribute a
request to an agent? What can a receiver still trust after a restart or
disconnect?

## Answer

Enrollment authenticated a service, not an agent or the action it requested.
The Buzz runs verified signed events and owner attestations, but the lab
receiver still had to decide what to allow and check that authority at action
time. A sender recovered four queued requests after a process kill; it did
not establish a general durability or exactly-once guarantee. Renewal and
active revocation were separate behaviors: the latter needed an explicit
revocation checker.

The C4 and request sequence diagrams are design inputs, not test results.
The experiments below distinguish product components used by the harness
from lab-only policy, and the hosted two-network evidence from local runs.

## Five isolated models (PL-2598)

### 1. Single approval with tsnet and Smallstep

Evidence: report-only; see the original [PL-2598 experiment report](https://linear.app/punt-labs/issue/PL-2598).

Real `tsnet`, local Headscale 0.28.0, and a local DERP relay were used. A
single approval simulated at the CLI took 865 ms; the mesh was ready in
9.49 s. The broker used WhoIs to scope enrollment to Display in 378 ms, and
`step-ca` 0.29.0 issued a one-hour certificate in 10 ms. The mTLS ping
returned 200 in 4 ms, the admin role got 403, and a client without a
certificate was denied. Restart took 3.733 s plus an 8 ms ping, reusing the
certificate with no new approval.

This did not test a browser login, WAN, or renewal. The service certificate
did not establish agent authorship.

### 2. Independent person introduction with Buzz NIP-OA

Evidence: [observed verification checks](./spike-evidence/introduction-evidence.json).

Real Buzz CLI/SDK and a Biff verifier exercised an introduction without a
directory or relay-profile lookup. Each side took two scripted steps; the
receiver needed a trusted handoff of the full person public key. All 20
driver commands exited zero. One intended event verified; four negative
cases were refused: unpinned owner, wrong event kind, modified content, and
an attestation for another agent.

A relay acknowledgment meant the relay took the event, not that the
receiver authorized it. Successful attribution alone conferred no action
permission.

### 3. Local signing for two agents on one OS account

Evidence: [final-run result rows](./spike-evidence/shared-signer-results.json).

Thirteen tests passed. Inherited channels and local tokens each handled
4,000 concurrent Ed25519 signing requests, with no cross-attribution across
8,000 requests. The final run's round-trip medians were 84 µs and 104 µs,
respectively. Across four runs p95 was 98–115 µs for channels and 108–132 µs
for tokens.

This attributed cooperative agents; it did not isolate untrusted processes
under one OS account. The envelope was not Buzz-compatible. The replay
cache was in memory; starting a new verifier did not preserve it.

### 4. Receiver grant versus signed session authorization

Evidence: [measured and simulated case outcomes](./spike-evidence/receiver-evidence.json).

Four measured tests exercised Biff event and owner-attestation verification
and delivery through local NATS/JetStream. Another 29 simulated tests
passed: 16 valid combinations used the stricter of the receiver's grant
and the signed session limit, and 13 exercised exceptions. Neither suite
reported a failure or skip.

The receiver's policy was simulated. “Act” was a returned label; no Lux
action ran.

### 5. Expiry and revocation while disconnected

Evidence: [observed loopback harness rows](./spike-evidence/synthetic-outage-results.json).
The separate synthetic request-policy check is report-only; see
[PL-2598](https://linear.app/punt-labs/issue/PL-2598).

The loopback Lux and NATS harnesses both exited zero. Six Lux and seven NATS
sections were marked pass, including probes and evidence sections.

- A connected Lux TLS session still echoed about 250 ms after certificate
  expiry; a fresh connection failed. Lux did not enforce a CRL in this
  setup. Replacing the whole CA rejected stale trust or credentials, and
  three of three pending calls resolved as `Lost()`.
- NATS observed connected delegation expiry about 216 ms after expiry.
  A stale delegation could not reconnect; after fresh credentials, three
  queued JetStream messages drained. A separate certificate denial used a
  lab auth callout, not native NATS CRL enforcement.
- In the synthetic request-policy check, two signed requests survived the
  disconnect in server JetStream. After fresh login the lab receiver echoed
  the valid control and denied the expired request at action time. This was
  not Buzz interoperability and did not test a sender's local durability
  or human re-approval.

## Four bounded follow-ups (PL-2601)

### 1. Browser approval and a real signed Buzz receiver decision

Evidence: report-only for these runs; see the original [PL-2601 follow-up report](https://linear.app/punt-labs/issue/PL-2601).

The hosted two-network lab run used Tailscale and required **one initial
approval per device**, not one approval spanning both. It observed only a
DERP relay path (30.1–35.5 ms), not a direct path.

| Check on the hosted lab pair | Observed result |
|------------------------------|-----------------|
| Smallstep-enrolled intended service | HTTP 200 in 409 ms; admin request returned 403 in 125 ms. |
| Service authentication | mTLS ping returned 200 in 100 ms; no-certificate connection rejected in 92 ms. |
| Real Buzz v0.5.2 with independently pinned lab public keys | Owner attestation verified for both events. The lab receiver allowed channel kind 9 in 127 ms and denied kind 40100 in 98 ms. |
| Fresh remote process | Online in 1,507 ms with the same certificate and no reapproval or re-enrollment. A fresh signed message was allowed in 141 ms. |

In a separate single-network run, headless browser OIDC approval paired a
Display for scoped Smallstep enrollment; restart took 3.724 s with no new
approval. That run used custom signatures. A second single-network run
used the real Buzz SDK/core: the lab receiver allowed kind 9 in 3 ms and
denied a kind 40100 canvas edit in 4 ms despite a valid owner signature.
A separate isolated Docker run joined Headscale in 901 ms, enrolled in
10 ms, and restarted in 1,694 ms with the same certificate and no new
approval; it did not check Buzz owner attribution.

The hosted trial combined networking, certificates and Buzz in a lab. It
was not a real Lux Process writing to a Hub and rendering on a Display.

### 2. Signing under separate OS identities

Evidence: report-only; see the original [PL-2601 follow-up report](https://linear.app/punt-labs/issue/PL-2601).

Two OS identities in a disposable Linux container used a separate signer
account over a local socket without copying private keys. Buzz and Biff
attributed 400/400 real events to the correct agent and owner across signer
and agent restarts (median 0.415 ms, p95 0.577 ms).

The lab checked permissions and identity mapping, assuming a trusted signer
and administrator. It did not establish hostile isolation, signer
replacement, or key recovery.

### 3. Offline Process-side retention and action-time authority

Evidence: [selected driver outcomes and timings](./spike-evidence/offline-buzz-excerpts.md).

The real Buzz SDK checked authority against the event creation timestamp,
not current permission at action time. Four requests survived a 2.355 s
simulated disconnect and sender SIGKILL in local storage, then drained in
73 ms. The lab receiver applied the first two requests in order and ignored
a retry after a lost acknowledgment. Two other requests passed Buzz but
failed the receiver's action-time checks: one had expired and the other
had lost permission.

Replaying the expired original was denied. A fresh owner attestation and
newly signed request succeeded. This was one small process-restart run, not
evidence for a full queue, disk sync on power loss, or deduplication after a
Hub restart. The C4 design's “verified” labels do not establish those results.

### 4. Smallstep renewal and explicit revocation during outages

Evidence: [observed lifecycle records](./spike-evidence/smallstep-lifecycle-results.jsonl).

One loopback run used `step-ca` 0.31.0 and Go mTLS with session tickets off.
Renewal took about 21–23 ms per CLI invocation without restarting the
listener. New connections used the renewed credentials; existing connections
kept their original credentials. After an outage of about 594 ms, renewal
resumed 217 ms after CA readiness with no human action.

| Check | Observed result |
|-------|-----------------|
| Expiry on an active connection | Stock TLS kept the connection usable more than 5 s after expiry. A separate lab connection with an explicit deadline closed 0.388 ms after expiry. |
| Revocation with a reachable CA | With signed CRL polling every 250 ms, the explicit checker closed a revoked active connection 246.5 ms after acknowledgment. A fresh rejection was observed at 271.9 ms. Stock TLS alone did not close an active connection on revocation or expiry. |
| Revocation status went stale during the outage | Fail-open allowed revoked access until certificate expiry, 12.248 s after acknowledgment. Fail-closed also stopped healthy access 20.8 ms after the CRL went stale; healthy access returned 57.6 ms after CA readiness. |
| Already expired or revoked credentials | Renewal was denied; fresh enrollment was required. |

These timings describe one short run, not upper bounds. The expiry deadline,
the CRL checker, and the stale-status policy were lab behavior, not shipped
Lux features.

## What remains open

- How enrollment and approval should work across devices, including recovery
  after expiry, revocation, or issuer rotation.
- What to do when revocation information is stale, and which actions can
  proceed in that state.
- Where durable requests live, how a full queue behaves, and what survives
  host power loss or restart of the actual Hub.
- How to enforce multi-tenant permissions and test isolation under hostile
  conditions. A service certificate, agent attribution and action permission
  are different checks.
