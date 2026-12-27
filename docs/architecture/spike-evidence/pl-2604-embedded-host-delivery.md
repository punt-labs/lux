# Embedded Host delivery: observed results

Provenance: PL-2604, supplied `spike-2-host-delivery-evidence.md`, measured
data-path table and race-detector test summary. Run date not recorded.

The Go prototype embedded file-backed JetStream and tsnet in one Host
service. Four local Process clients published ordered writes via loopback
NATS. In the direct-path test the Host dialed a distinct tsnet Hub peer
without an injected dialer; peer diagnostics and counters showed direct
WireGuard UDP. Both peers ran in one test process on one VM using a test
control plane, not hosted coordination.

## Direct data path

| Observation | Result |
|-------------|--------|
| Steady ordered writes | 400 applied, no loss or duplicate applications. |
| Workload start to final apply | 770.396 ms (519 writes/s). |
| Send-to-apply latency, p50 / p95 | 380.411 / 687.269 ms, including local publication and queueing. |
| Direct path discovery probe | 3.29 ms, not application latency. |
| Hub listener closed | 380 new writes accepted locally. |
| Listener reopened | 391 queued writes drained in 2.643 s. |
| Lost application acknowledgment | 1 replay, 0 duplicate Hub applications. |
| Combined steady and disruption phases | 800 unique applications, with strict per-Process order and contiguous JetStream stream sequence. |

## Race-detector results

| Check | Outcome | Elapsed (s) |
|-------|---------|-------------|
| Concurrent ordered delivery | Pass | 0.61 |
| Partition and recovery | Pass | 2.57 |
| Clean Host restart durability | Pass | 1.62 |
| Embedded JetStream and tsnet coexistence | Pass | 0.09 |
| Delivery over tsnet | Pass | 9.91 |

The clean Host restart used injected loopback transport, not tsnet. The
direct-path interruption closed the Hub listener; it did not cut a WAN link
or restart the Hub. Hub deduplication was in memory. The prototype
forwarded one unacknowledged write at a time under the race detector. These
are lab observations, not estimates for WAN, NAT, relay throughput, power
loss, or production load.
