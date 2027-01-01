# Lux architecture spikes

These are experiment results, not a description of a shipped stack. An
experiment can pass without proving that an approach is ready to ship. For
the governing design, see [Cross-host transport and trust](./target/crosshost.md).

## What was done

| Findings | Evidence | Decision |
|----------|----------|----------|
| [Terminal bytes through the Hub](./terminal-via-hub-spike.md) | Done: measured direct and relayed terminal traffic, including a real Display, a Hub restart, and a two-host run. Report-only here; see [PL-2443](https://linear.app/punt-labs/issue/PL-2443). | Operator ruling recorded: terminal bytes go through the Hub. The network leg must authenticate its peer. |
| [Network connectivity and mTLS enrollment](./network-connectivity-spikes.md) | Done: five isolated prototypes compared recovery, persistence, and enrollment. See the [observed rows](./spike-evidence/network-spikes-excerpts.md) and [PL-2558](https://linear.app/punt-labs/issue/PL-2558). | The comparison did not select a connectivity approach or CA provider. It does not change the existing mTLS decision (DES-090). |
| [Trust, enrollment and authorization](./trust-enrollment-spikes.md) | Done: five isolated models and four bounded follow-ups. See the evidence index below. | No architecture ratified. The two-network run required separate initial approvals for the two devices. |
| [L2/L3 components](./l2-l3-component-spikes.md) | Six experiments with evidence (PL-2603 through PL-2608). The Local Signer shows partial proof. | Isolated component tests, not an integrated stack or architecture decision. |
| [Display locator and handoff (PL-2607)](./spike-evidence/pl-2607-cross-machine-handoff.md) | [Earlier one-VM Display handoff evidence](./spike-evidence/pl-2607-display-locator-replica.json) and [Cloud–okinos events](./spike-evidence/pl-2607-cross-machine-handoff.jsonl). Both Hubs followed the replacement Display across machines, replayed their scenes, and handled only their own clicks. | Configured locator and headless click stimulus; no production discovery, rendered UI, or layout recovery. |
| [Signer isolation](./spike-evidence/pl-2605-signer-isolation.md) | Partial proof: a containerized Buzz CLI signed through an outside signer without the key directory mounted; 47/50 and 46/50 sends accepted. Follow-up in [PL-2605](https://linear.app/punt-labs/issue/PL-2605). | No architecture ratified. A stand-in signer, with no adversarial testing of the container. |

Trust run data: [shared signer](./spike-evidence/shared-signer-results.json),
[receiver](./spike-evidence/receiver-evidence.json),
[introduction](./spike-evidence/introduction-evidence.json),
[synthetic outage](./spike-evidence/synthetic-outage-results.json),
[offline Buzz](./spike-evidence/offline-buzz-excerpts.md), and
[Smallstep lifecycle](./spike-evidence/smallstep-lifecycle-results.jsonl).
The isolated single-approval enrollment and hosted follow-ups without
supplied run data are report-only; see
[PL-2598](https://linear.app/punt-labs/issue/PL-2598) and
[PL-2601](https://linear.app/punt-labs/issue/PL-2601).

## What later landed

- The Hub now carries terminal bytes. Its
  [terminal tunnel](../../src/punt_lux/hub/terminal_tunnel.py) dials the
  Display and relays to its local terminal daemon. The historical
  measurement harness is not in the main tree.
- The Go `lux-trust` CLI provisions loopback mTLS and pairs remote hosts.
  Automated evidence: [loopback mutual TLS](../../packages/lux-trust/internal/enroll/enroll_test.go),
  [SSH-assisted enrollment and install checks](../../packages/lux-trust/internal/enroll/remote_test.go),
  and [service activation after join](../../packages/lux-trust/cmd/lux-trust/join_services_test.go).
  SSH is for setup only; neither those tests nor the lab evidence below
  demonstrate the rendered product over a WAN.

## What remains unproven

- A real Lux Process writing to a Hub and rendering on a Display over a
  WAN with the production stack. The hosted run combined networking,
  certificates and Buzz in a lab, not those Lux components end to end.
- Direct connectivity through real WAN NAT or carrier-grade NAT with real
  Lux traffic. The two-network trust run observed a relay path, not a direct
  one. WAN latency, packet loss and silent blackholes were not systematically
  tested.
- Sleep, wake, and Wi-Fi roaming across operating systems, including macOS
  and Windows.
- Durability over long outages and power loss; production CA key rotation
  and recovery. The synthetic whole-CA replacement case is not a CA
  key-rotation workflow.
- Full-queue behavior, disk sync on power loss, and deduplication after
  restarting the production Lux Hub. The standalone durable-log prototype
  recognized retries after a process kill; the C4 design's “verified” labels
  are not lab results for the production path.
- Active-connection revocation without an explicit checker: stock TLS did
  not close open connections on expiry or revocation. The Smallstep lab
  needed a deadline for expiry and a revocation checker for revoked peers.
- Multi-tenant access controls, isolation against hostile peers, and scale.
- Automatic Hub-to-Hub gossip or shared-log convergence in Lux. The
  standalone durable-log prototype converged after manual snapshot exchange;
  replicating a test stream between brokers did not test Lux convergence.
