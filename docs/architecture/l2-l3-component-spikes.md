# Lux L2/L3 component spikes

These experiments ask whether individual technology pieces can do the jobs
the Lux design needs: storing Hub history, delivering writes, signing and
authorizing requests, finding the active Display, and restoring its layout.
They are not an integrated Lux stack or architecture decisions. The linked
evidence contains the observed timings, checks, and run limits.

## 1. Durable Hub log — PL-2603

**Can two Hubs keep local history and converge after they can communicate
again?** Two standalone SQLite WAL/FULL logs converged on the same
deduplicated history after manual snapshot exchange. The prototype recovered
acknowledged writes after a process kill and recognized retries. This
supports the storage and merge mechanism in the lab; automatic Hub-to-Hub
replication, integration into Lux, and power-loss durability were not tested.

[Linear issue](https://linear.app/punt-labs/issue/PL-2603) ·
[Observed scenarios](./spike-evidence/pl-2603-durable-hub-log.json)

## 2. Embedded Host delivery — PL-2604

**Can one Host service combine a durable local queue with overlay
delivery?** A Go prototype embedded JetStream and tsnet, carried ordered
writes to a Hub peer over direct WireGuard, and drained queued writes when
the Hub listener returned. The peers shared one VM. Clean Host restart
durability was checked separately with a loopback adapter, not over the
overlay; Hub restart durability was not checked.

[Linear issue](https://linear.app/punt-labs/issue/PL-2604) ·
[Observed delivery and test results](./spike-evidence/pl-2604-embedded-host-delivery.md)

## 3. Local Signer and Key Directory — PL-2605

**Can a temporary agent sign through a local signer while a receiver verifies
the owner independently using the key directory?** **Partial proof.** With a
prototype signer, 47 of 50 sends reached the relay and were read back, and
the recipient correctly attributed all 47. The other three stopped at the
local client before sending. Attribution depended on previously trusted
owner identities, not the directory alone. The lab did not establish
isolation of long-term agent keys from callers.
A [follow-up run](./spike-evidence/pl-2605-signer-isolation.md) kept the key
directory out of a containerized caller's filesystem; its limits are recorded
there.

[Linear issue](https://linear.app/punt-labs/issue/PL-2605) ·
[Observed signer and attribution results](./spike-evidence/pl-2605-local-signer-key-directory.md)

## 4. Combined Hub trust checks — PL-2606

**Can the Hub check service identity, agent signature, owner delegation and
receiver permission together before changing state?** A lab gate wired to
real Lux REST and Hub components accepted the authorized write, denied the
negative cases without changing state, and allowed the authorized read.
This exercised the four checks together on loopback with local Biff
verification, not the shipped entry point or a live Buzz service.

[Linear issue](https://linear.app/punt-labs/issue/PL-2606) ·
[Observed decisions and state checks](./spike-evidence/pl-2606-hub-trust-checks.json)

## 5. Display Locator and Replica Publisher — PL-2607

**Can two Hubs follow the active Display to another machine without losing
their scenes or misrouting clicks?** Yes, in the configured lab. The initial
TASK-62 runs used loopback and isolated network namespaces on one
shared-kernel VM. The follow-up used separate Cloud and okinos machines:
both original Hubs republished to an empty Display on okinos after the Cloud
Display was killed. Display B installed both scenes in **224.21 ms** after
its listener started. The two D21 clicks each reached only the owning Hub.
Production discovery, rendered UI, and layout recovery were not tested.

[Linear issue](https://linear.app/punt-labs/issue/PL-2607) ·
[TASK-62 loopback and namespace evidence](./spike-evidence/pl-2607-display-locator-replica.json) ·
[Cloud–okinos handoff method and evidence](./spike-evidence/pl-2607-cross-machine-handoff.md)

## 6. Layout metadata and recovery — PL-2608

**Can a new Display reconstruct Rooms and frame placement from off-Display
storage?** A fresh headless Display restored layout from file-backed
JetStream KV without the old profile. It kept the unavailable Hub's
placements for later arrival, and a stale write was rejected and reapplied
explicitly. This exercised real Lux layout codecs and a clean broker restart
with simulated Hub arrivals; it did not move a physical laptop or test live
scene replay or rendering.

[Linear issue](https://linear.app/punt-labs/issue/PL-2608) ·
[Related layout design (PL-2555)](https://linear.app/punt-labs/issue/PL-2555) ·
[Observed recovery scenarios](./spike-evidence/pl-2608-layout-recovery.json)
