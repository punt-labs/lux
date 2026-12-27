# Network connectivity and mTLS enrollment: spike findings

Status: five standalone experiments
([PL-2558](https://linear.app/punt-labs/issue/PL-2558); enrollment context in
[PL-2011](https://linear.app/punt-labs/issue/PL-2011)). See the original
[comparative report](https://linear.app/punt-labs/document/network-connectivity-and-mtls-enrollment-spikes-comparative-report-12795fb00866).
The [spike index](./spikes.md) separates results from architecture decisions.

## The question

What recovers after a disconnect or restart, what requires an operator, and
what does each connectivity or certificate enrollment option leave to the
application?

## Answer

The overlay and direct transports restored connectivity in the tested faults,
but detecting a stalled connection mattered as much as the choice of transport.
Core NATS resumed live traffic but did not replay it; JetStream did, sometimes
well after the link was healthy. Smallstep automated certificate renewal when
the CA was available. The daemonless baseline removed the persistent CA
service, not the work of renewal and revocation distribution.

These were isolated Linux tests: containers on one VM or loopback processes,
with no Lux product code, real Display, or combined stack. Docker disconnects
stand in for link failures. Timings are observations within each lab, not
cross-lab performance comparisons.

## 1. Embedded tsnet and local Headscale

Evidence: [run excerpt and observed timings](./spike-evidence/network-spikes-excerpts.md#embedded-tsnet-and-local-headscale).

**Expected:** Three nodes exchange traffic, persist identity across a restart,
recover after a 30 s cut, and reach both hubs from a second container without
SSH. **Result:** 4/4 acceptance tests passed; five trials per timed disruption
and move case.

Two hub probes and one client probe embedded `tsnet`; Headscale coordinated
them. The node binary was 33 MB; observed memory was about 11 MiB per node and
13 MiB for Headscale.

| Observation | Result |
|-------------|--------|
| First exchange after restoring a 30 s partition | Plain TCP stream: about 21.0 s median. Some writes completed with round trips of about 51 s. Redial after 3 s without an acknowledgment cut post-heal medians to 0.09 s (client cut) and 0.11 s (hub cut). |
| Hub restarted with persisted state | Rejoined without a new auth key: 1.12 s median with a new dial for each message, 1.94 s with the watchdog. |
| Client started in a second container | Reached both hubs in 1.23 s median using copied state or 2.14 s with fresh state and a single-use enrollment key. |
| Headscale stopped for 30 s | The already-direct hub pair exchanged 112 messages. Relayed traffic stopped and the restarting hub could not rejoin; after Headscale returned, traffic recovered in approximately 7.0 s (relayed) and 10.5 s (restarted hub). |

Persisted state avoided re-enrollment but had to be protected and carried over.
The lab disabled log uploads with `envknob.SetNoLogsNoSupport`. The overlay
did not provide durable message replay.

## 2. NATS leaf nodes and JetStream

Evidence: [observed leaf and gateway trial rows](./spike-evidence/network-spikes-excerpts.md#nats-leaf-nodes-and-jetstream).

**Expected:** Local and routed Core NATS traffic, persisted offline JetStream
messages, and recovery after restarting a leaf. **Result:** 4/4 acceptance
tests passed in each of three clean trials. The leaf-to-hub mTLS checks
included rejecting an untrusted client.

| Observation | Result |
|-------------|--------|
| Core publish-to-receive p50 | 68–77 µs leaf-local, 106–121 µs leaf-to-hub (500 sequential samples per path). |
| Across three 30 s cuts | Core delivered 817/817 locally and 0/817 at the hub during or after the cuts. The hub sourced 817/817 JetStream messages in order, without gaps or duplicates. |
| After restoring connectivity | Link observed in 650–1,405 ms; existing Core subscriptions resumed in 651–1,405 ms; JetStream catch-up observed in 764–1,529 ms. The backlog observation is an upper bound. |
| Leaf restart | 425–430 ms to link, original client callback, and resumed traffic on old subscriptions. A file-backed record survived restart. |

### Two-hub gateway addendum

Four brokers (two hubs, two leaves) passed all three trials. Hub-to-hub Core
delivery p50 was 178–189 µs. Across three 30 s transit cuts, Core delivered
889/889 locally and 0/889 remotely; JetStream sourced 889/889 in order.
Gateways and live Core traffic recovered in 0.77–0.94 s, but JetStream
catch-up was observed at 20.1–30.1 s. A healthy gateway did not mean the
replica had caught up.

Restarting the second hub took 1.31–1.58 s to restore gateway and Core
traffic, and 2.09–2.15 s to receive the next sourced record. The second
leaf's client did not reconnect. These are broker behavior results, not a
decision to deploy NATS locally, in the cloud, or in a mixed topology.
Durable delivery required a separate local JetStream write and a remote source.

## 3. Direct mTLS over HTTP/2 and QUIC

Evidence: [observed recovery timings and relay capture summary](./spike-evidence/network-spikes-excerpts.md#direct-mtls-over-http2-and-quic).

**Expected:** Direct and relayed mTLS, recovery after address or link change,
and restart recovery. **Result:** 4/4 acceptance tests passed with the lab
adaptations, with five trials per watchdog timing and two per stock-transport
control. The prototype was 831 non-test lines of Go, with an 8.6 MB binary
and 12.1 MB scratch image.

| Observation | Result |
|-------------|--------|
| Address change, 2 s watchdog and Linux socket adaptation | QUIC kept its connection in 42–61 ms median across direct and relayed paths; TCP opened a new one in 2,005–2,025 ms. |
| 30 s cuts with watchdog | First echo in 334–422 ms median across the client-side and relay-to-hub cuts. |
| Hub restart with watchdog | 328–331 ms median for TCP, 2,051–2,075 ms for QUIC. |
| Stock direct transport | TCP recovered in 0/2 trials within 20 s of an address change and took 24.6–25.3 s after a 30 s cut. Stock QUIC closed the connection on the first unreachable send; the migration test failed without the socket adaptation. |
| Relayed confidentiality check | No plaintext probe marker found in 19,547 TCP bytes or 35,602 UDP bytes observed at the relay. The endpoints, not the relay, terminated mTLS. |

The relay kept per-flow state in memory, did not authenticate clients itself,
and needed to dial a reachable hub. It did not establish a path to a hub
behind NAT. No discovery, automatic fallback, offline buffering or
certificate lifecycle was tested.

## 4. Smallstep enrollment

Evidence: [observed acceptance results and lifecycle timings](./spike-evidence/network-spikes-excerpts.md#smallstep-enrollment).

**Expected:** Separate tool and dev CAs, remote enrollment, renewal and
revocation, and standard PEM consumption. **Result:** 5/5 acceptance tests
passed. Setup ran two `step-ca` daemons and an optional renewal process.
The image was 194.4 MB; the `step-ca` and `step` binaries were 52.9 MB and
43.0 MB. Observed RSS was about 45 MiB per CA and 35 MiB for the renewer.

- Enrollment took 677 ms. The CA rejected reuse of the single-use JWK
  enrollment token.
- With five-minute lab credentials and a six-second renewal cadence, the
  first renewal was observed at 6.4 s. Renewal survived a CA restart
  (59.4 s to the next renewal observed in that exercise) without another
  enrollment token.
- The revocation request took 72 ms; from its start to the first
  CRL-enforcing handshake rejection took 478 ms. Default TLS still accepted
  that leaf.
  The test's handshake callback checked the CA for revocation, making the CA
  an online dependency for that policy.
- A Go server and Python standard-library client consumed PEM without an
  enrollment SDK. Rust was not tested. Mode-0600 files did not establish a
  boundary between mutually untrusted apps sharing an OS account.

## 5. Daemonless mTLS enrollment

Evidence: [observed loopback timings](./spike-evidence/network-spikes-excerpts.md#daemonless-mtls-enrollment).

**Expected:** Use the same PEM interface without a resident CA. **Result:**
All acceptance checks passed in one loopback run. A foreground enrollment
server was needed for pairing or renewal, but no daemon stayed running.
Bootstrap took four CLI commands and no prompts. The static Go binary was
10.8 MB; the Go and Python lab programs had no external module or package
dependencies.

| Observation | Result |
|-------------|--------|
| Enrollment | 12.2 ms over loopback TLS with a single-use, app-bound pairing token and a CA pin. |
| Renewal | 5.9 ms with a manual CLI invocation, before expiry. |
| Revocation | Revoking and writing the CRL took 12.2 ms; the Python-to-Go handshake rejection took 275.8 ms including Python startup. |
| PEM interoperability | The Go server accepted renewed credentials and rejected revoked credentials and credentials from the wrong trust domain. |

The operator still had to deliver the pairing material, run renewal and
distribute the CRL. The lab used unencrypted keys protected by filesystem
permissions. Recovery after expiry was not automated.

## What these runs did not cover

None tested real NAT or carrier-grade NAT, WAN delay/loss/blackholes,
cross-OS roaming, long outages, power-loss durability, hostile isolation,
or production-scale load. Broker stream recovery is not application-state
convergence. The [trust follow-ups](./trust-enrollment-spikes.md) tested a
bounded WAN relay path and certificate behavior during short CA outages;
they do not close those gaps.
