# Connectivity and enrollment: observed rows

These are selected rows from the supplied lab run data and primary results
reports, not a pooled benchmark. Dates below identify runs where the supplied
source records a date.

## Embedded tsnet and local Headscale

Provenance: supplied overlay run log and findings, 2026-12-26. The log reports
`PASS` for the three-node exchange, Hub restart, partition heal, and client
move tests. The findings give these post-heal timings over five trials per
row:

| Cut | Probe | Minimum (s) | Median (s) | Maximum (s) |
|-----|-------|-------------|------------|-------------|
| Client, 30 s | Stream | 21.00 | 21.01 | 21.12 |
| Client, 30 s | Watchdog | 0.06 | 0.09 | 1.08 |
| Hub, 30 s | Stream | 20.93 | 21.02 | 21.10 |
| Hub, 30 s | Watchdog | 0.07 | 0.11 | 1.13 |

## NATS leaf nodes and JetStream

Provenance: supplied NATS lab results README, measured-results and two-hub
addendum tables. Run date not recorded in the README.

| Experiment and observation | Trial 1 | Trial 2 | Trial 3 |
|----------------------------|---------|---------|---------|
| Leaf: JetStream offline received / published | 272/272 | 272/272 | 273/273 |
| Leaf: Core offline received locally / at hub | 272 / 0 | 272 / 0 | 273 / 0 |
| Leaf: heal to backlog observed at hub (ms) | 973.0 | 764.4 | 1,529.2 |
| Gateway: JetStream offline received / published | 296/296 | 297/297 | 296/296 |
| Gateway: Core offline received locally / remotely | 296 / 0 | 297 / 0 | 296 / 0 |
| Gateway: heal to Core resuming both ways (s) | 0.768 | 0.937 | 0.912 |
| Gateway: heal to JetStream backlog observed remotely (s) | 20.093 | 30.148 | 20.164 |

## Direct mTLS over HTTP/2 and QUIC

Provenance: supplied direct-transport findings, dated 2026-12-26. The table
shows median milliseconds to first echo, with the watchdog and five trials
per cell.

| Fault | Direct TCP/HTTP2 | Direct QUIC | Relayed TCP/HTTP2 | Relayed QUIC |
|-------|------------------|-------------|-------------------|--------------|
| Address change | 2,005 (new) | 61 (kept) | 2,025 (new) | 42 (kept) |
| 30 s client outage | 419 | 422 | 378 | 375 |
| Hub restart | 331 | 2,051 | 328 | 2,075 |

The relay capture contained no plaintext probe marker in 19,547 TCP bytes and
35,602 UDP bytes. A plaintext control through the same relay was detectable.

## Smallstep enrollment

Provenance: supplied Smallstep acceptance results report; run date not
recorded in the report. The run reported 5 passed, 0 failed.

| Observation | Value |
|-------------|-------|
| Remote enrollment | 677 ms |
| Renewal daemon start to changed leaf | 6.423 s |
| CA restart request to renewed leaf, same daemon | 59.365 s |
| Revocation command round trip | 72 ms |
| Revocation request start to first CRL-enforcing rejection | 478 ms |

## Daemonless mTLS enrollment

Provenance: supplied daemonless enrollment README, comparison snapshot from
one successful Linux run. Run date not recorded in the README.

| Observation | Wall time (ms) |
|-------------|----------------|
| Loopback TLS enrollment | 12.150 |
| CLI renewal | 5.852 |
| Revocation and CRL write | 12.162 |
| Revoked leaf rejected on next handshake, including Python startup | 275.835 |
