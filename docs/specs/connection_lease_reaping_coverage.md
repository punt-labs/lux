# Connection-Lease Reaping: Test-Partition Coverage Audit

Companion to `docs/specs/connection_lease_reaping.tex`, following the same format as
`docs/specs/frame_expiry_coverage.md`. The partitions below name the behaviours a
test must exercise and the tests that exercise them against the real code.

## Spec-operation → code mapping

The spec's `Read`, `Depart`, `TimedReap` and `Claim` operations are realized by
`ClientLifecycle` (`src/punt_lux/hub/client_lifecycle.py`), the one coordinator
every departure funnels through, over `HubClientRegistry`
(`hub_clients.py`), `ClientSession` (`client_session.py`), `SessionLease`
(`session_lease.py`), `OwnerTracker` (`owner_tracker.py`), `Owner`
(`owner.py`), `DepartureCascade` (`departure_cascade.py`), and
`HubDisplay.apply` (`hub_display.py`). `LeaseReapSweep`
(`lease_reap_sweep.py`) drives the timer.

| Spec operation | Code |
|---|---|
| `Connect` | `ClientLifecycle.arrive` / `identify` / `attach` → `PresenceWrites.record` → `HubClientRegistry` — upsert semantics, "any contact is a renewal" |
| `Renew` | `ClientLifecycle.contact` and the renewal inside `PresenceWrites.record` with no identity argument — contact that is not itself a write |
| `TransportDies` | not a Hub-observable event of its own for a client-registry connection: the lease lapses with no further contact |
| `LeaseLapse` | `SessionLease.is_live` returning `False` for a registered session, whatever the transport is doing |
| `Read` | `HubClientRegistry.named_sessions` / `live_sessions` / `sessions`: non-destructive, they filter to the live set and never mutate the registry |
| `Depart` | `ClientLifecycle.depart`: under the store lock, discards the session, withdraws its services, ends its calls, releases its ownership (`OwnerTracker.release_all`), and runs the departure cascade. Graceful disconnect and the SDK's idle-reap both reach it through `session_cleanup.py` → `lifecycle.disconnect_connection` |
| `Claim` | `HubDisplay.apply`: under the store lock, renews the caller (`ClientLifecycle.contact`), then departs every *other* lapsed connection (`depart_lapsed` with the caller excluded), then performs the ownership check |
| `TimedReapBegin` | the registry-and-ownership half of `ClientLifecycle.depart_lapsed`: `PresenceWrites.reap_lapsed` and `OwnerTracker.release_departed` |
| `TimedReapEnd` | the cascade tail of `depart_lapsed`: `DepartureCascade.run_all`, covering subscriptions and the writer binding (`Hub.on_disconnect`) and the transport-owned sinks (`inbox.drop_session`, the menu prune) |
| timer | `LeaseReapSweep.run` calls `depart_lapsed(frozenset())` on the Hub event loop at a fixed poll interval below the shortest lease term |
| `Activate` | an abstract collapse of `SubscriptionRegistry.subscribe`, `Hub.register_writer`, and a peer's `publish` landing a message in the connection's own inbox queue; each real operation has its own tests |
| `cascadeFor` (model-only device) | stands for the store lock held across one departure coordinator's critical section: every mutating `ClientLifecycle` method takes the same `StoreLock.write()`, so a reconnect cannot land inside an open cascade |
| `hasSubs`, `hasWriter`, `inboxNonEmpty` | `SubscriptionRegistry._by_connection`, `Hub.has_writer` / `WriterRegistry`, and the per-connection `inbox.py` queue depth, each coarsened to "is there any" |

## Operation partitions and their tests

Test files are under `tests/wire/model/` unless a path says otherwise. A cell
that says "none" is a gap: no test exercises that behaviour in isolation.

| Partition | Meaning | Covering test |
|---|---|---|
| C1 | a fresh `Connect` registers a new connection with a live lease and no owned scenes | `test_hub_clients.py::test_record_with_identity_registers_an_unseen_connection`; `test_client_session.py::test_session_starts_unidentified_with_a_grace_lease` |
| C2 | `Connect` on an already-registered connection is a renewal, not a second session (I4: no ownership touched) | `test_hub_clients.py::test_record_is_idempotent_and_stamps_once` |
| C3 | `Connect` under an identity another, still-live connection already holds does not evict, preempt, or touch the other's ownership (I4) | `test_hub_display_ownership.py::test_a_reconnect_before_reap_is_blocked_from_the_predecessors_scene`; `test_hub_clients.py::test_two_clients_that_are_both_here_keep_the_names_they_were_given` |
| R1 | an explicit, non-write contact renews the lease while the transport is alive | `test_client_session.py::test_renewed_keeps_identity_and_connect_time_but_extends_the_lease`; `test_hub_clients.py::test_any_contact_renews_the_lease` |
| **RD1 (read is non-destructive)** | `named_sessions`/`live_sessions`/`sessions` never remove a lapsed session from the registry, however long after the lapse they are called; the registry entry, and the ownership it carries, are still there on the next call | `test_hub_clients.py::test_no_read_ever_removes_a_lapsed_session`; `test_hub_clients.py::test_live_sessions_filters_an_expired_session_without_sweeping_it` |
| **RD2** | reading through a lapsed connection any number of times, with no intervening departure or `apply`, never changes ownership | `test_hub_display_ownership.py::test_a_read_alone_never_releases_or_strands_a_lapsed_connection` |
| **GD1 (graceful departure releases)** | `depart` on a connection with a live transport and an unlapsed lease (an ordinary clean session end, not a timeout) atomically deregisters it and releases ownership of every scene it owned; the scene content stays standing | `test_hub_display_ownership.py::test_departing_a_connection_releases_ownership_but_keeps_the_content`; `test_lifecycle.py::test_disconnect_leaves_the_sessions_scenes_standing` |
| GD2 | `depart` on a connection that owns no scenes is a no-op on ownership | `test_owner_tracker.py::test_release_all_is_a_noop_for_a_connection_that_owns_nothing` |
| GD3 | the SDK's idle-reap path (`session_cleanup.py`'s teardown legs) funnels into the same `disconnect_connection` as an explicit client disconnect, and a failing leg never starves the other | `tests/hub/test_session_cleanup.py::TestSessionCleanup::test_both_legs_run_on_the_happy_path`; `tests/hub/test_session_cleanup.py::TestSessionCleanup::test_failing_leg_does_not_starve_the_other` |
| **WR1 (write renews the lease)** | a successful `apply` renews the calling connection's own lease | `test_hub_display_ownership.py::test_a_lapsed_writer_survives_its_own_next_apply` |
| **SR1 (self-reap on write)** | a connection whose lease has lapsed under a transport that never died still succeeds at its own next `apply`, keeps its registration, and keeps every scene it owned: it is never swept by its own write | `test_hub_display_ownership.py::test_a_lapsed_writer_survives_its_own_next_apply` |
| SR2 | a connection that keeps renewing is never swept by the repeated `apply` sweeps | `test_hub_display_ownership.py::test_continuous_renewal_keeps_ownership_through_repeated_reap_triggers` |
| SR3 | `apply`'s embedded sweep releases a genuinely different, lapsed connection's scenes as a side effect of another connection's write, isolated from the self-exclusion SR1 tests | `test_hub_display_ownership.py::test_reap_of_a_dead_connection_releases_its_scenes` |
| **TR1 (timed reap on an idle Hub)** | kill the connection's transport, wait one lease interval, and do nothing else (no read, no other connection's write, no explicit disconnect): the connection is dropped from the registry and every scene it owned becomes unowned | `test_hub_display_ownership.py::test_a_lapsed_connection_is_reaped_by_the_timer_alone_on_an_idle_hub`; `test_lease_reap_sweep.py::test_sweep_reaps_a_lapsed_connection_with_no_other_activity` |
| TR2 | the timer's reap and a graceful `depart` firing on the same connection leave the registry and ownership in the identical state in either order: same predicate, same postcondition | none in isolation; the model-check covers both orders |
| TR3 | the timed reap of a connection that owns no scenes is a no-op on ownership, as for `depart` and `apply`'s sweep | `test_owner_tracker.py::test_release_all_is_a_noop_for_a_connection_that_owns_nothing`; `test_hub_display_ownership.py::test_reaping_a_connection_with_no_side_state_touches_nothing_new` |
| TR4 | the timed reap never fires on a connection whose lease is still live, however long the timer has run: the periodic check is a filter, not an unconditional sweep | `test_hub_clients.py::test_reap_lapsed_is_empty_and_a_no_op_when_nothing_has_lapsed`; `test_lease_reap_sweep.py::test_sweep_is_empty_when_nothing_has_lapsed`; `test_hub_display_ownership.py::test_reap_lapsed_leases_touches_no_scene_when_nothing_has_lapsed` |
| **CC1 (cascade complete on the timer)** | a connection reaped purely by the timer loses its subscriptions and writer binding, and its transport sinks fire, in the same cascade that removes it from the registry and releases its scenes | `test_hub_display_ownership.py::test_a_timer_reaped_connection_loses_its_full_cascade_not_just_registry_and_ownership` |
| CC2 | `apply`'s embedded sweep-of-others clears the swept connections' subscriptions and writer binding and fires their sinks, exactly as it releases their scenes | `test_hub_display_ownership.py::test_apply_clears_a_swept_connections_full_cascade_as_a_side_effect` |
| CC3 | a connection with no subscription, no writer, and no queued inbox message is a no-op on the cascade legs when reaped by any trigger | `test_hub_display_ownership.py::test_reaping_a_connection_with_no_side_state_touches_nothing_new` |
| **RR1 (reconnect races reap)** | a same-identity reconnect that lands while a reap's cascade is open for that connection id waits on the store lock until the cascade completes, never observing, and never being overwritten by, a partially applied cascade | `test_hub_display_ownership.py::test_a_reconnect_never_lands_inside_an_open_departure_cascade`; every registry write completes under the store lock: `test_client_lifecycle_lock_order.py::test_every_registry_write_completes_while_the_store_lock_is_held` |
| RR2 | once a reconnect under the same identity as a just-reaped connection completes, its writer binding is the fresh one `ensure_writer` installs, not a stale one left over from before the reap | `test_inbox.py::test_ensure_writer_installs_a_fresh_writer_after_a_same_identity_reap` |
| KT1 | a connection whose transport has died, once departed (gracefully or by the sweep), is dropped from the registry and every scene it owned becomes unowned in the same step | `test_hub_display_ownership.py::test_reap_of_a_dead_connection_releases_its_scenes` |
| KT2 | a connection making continuous, renewing contact is never a candidate for `LeaseLapse`, however long it has been in use | `test_hub_clients.py::test_continuous_renewal_prevents_lease_lapse`; `test_hub_display_ownership.py::test_continuous_renewal_keeps_ownership_through_repeated_reap_triggers` |
| KT3 | departing (gracefully or by lapse) a connection that owns no scenes is a no-op on ownership | `test_owner_tracker.py::test_release_all_is_a_noop_for_a_connection_that_owns_nothing` |
| RB1 (reconnect before departure) | a new connection under the same identity connects while the old one is still registered: the new connection can claim any scene the old one does not own, but is blocked from a scene the old one still owns until the old one departs | `test_hub_display_ownership.py::test_a_reconnect_before_reap_is_blocked_from_the_predecessors_scene` |
| RD3 (reconnect during departure) | a new connection's `Connect` interleaved with the old connection's `LeaseLapse` and departure in either order produces the same end state | the in-cascade interleaving: `test_hub_display_ownership.py::test_a_reconnect_never_lands_inside_an_open_departure_cascade`; the other orders by the model-check only |
| RA1 (reconnect after departure) | a new connection that connects only once the old one has fully departed can immediately claim the scene the old one used to own | `test_hub_display_ownership.py::test_a_reconnect_after_reap_claims_the_released_scene` |
| MI1 (multiple identities) | two connections of different identities, one departed and one live, never interact: the live one's claims are never blocked by the other's ownership | `test_hub_display_ownership.py::test_reaping_one_identitys_connection_never_blocks_an_unrelated_identity` |
| CL1 | a claim on an unowned scene succeeds unconditionally for any live connection | `test_owner_tracker.py::test_require_ownership_passes_silently_for_an_unrecorded_element` |
| CL2 | a claim on a scene the caller already owns is idempotent | `test_owner_tracker.py::test_require_ownership_passes_silently_for_the_owner` |
| CL3 | a claim on a scene owned by a different, still-live connection is refused (`HubOwnershipError`) | `test_owner_tracker.py::test_require_ownership_raises_for_a_different_live_owner` |

Partitions in **bold** are the direct coverage requirement for the defects the
model closes: RD1 and RD2 (a read that sweeps without releasing), GD1 (a
departure that leaves ownership behind), WR1, SR1, SR2 and SR3 (a write that
reaps its own caller), TR1 (a connection no one else ever touches), CC1 (a
timer-reaped connection that keeps its subscriptions and writer), and RR1 (a
reconnect that lands inside an open cascade). A suite that covers only some of
these looks complete and still misses the rest; TR1 exercises an otherwise-idle
Hub, which none of the others does, and CC1 asserts the subscriptions, writer
binding, and sinks, which TR1 does not.

Trace lengths quoted in `docs/specs/connection_lease_reaping.tex`'s Fidelity section
are illustrative witnesses from a specific run, not a reproducible artifact:
ProB's search order is not obliged to return the same trace on every
invocation. The `FOUND`/`NOT found` verdict itself is deterministic and is what
the gate checks.

## The invariants, and how they are checked

Checks run against `docs/specs/connection_lease_reaping.tex` with `probcli` at
`DEFAULT_SETSIZE 2`; the goal predicates are in the spec's Verification and
Fidelity sections.

- **I1.** A connection whose transport is gone is unconditionally reaped
  eventually. Checked by reachability of the positive outcome
  (`TransportDies`; `Depart`, or `TransportDies`; `LeaseLapse`;
  `TimedReapBegin`; `TimedReapEnd`, both complete) and, for the unconditional
  half, by inspection: `TimedReapBegin`'s guard, `c? \in registered \land
  lease~c? = llapsed`, mentions no other connection and no read, so a periodic
  caller satisfies it with no external signal. The check also holds with `CONN`
  bounded to a single element, which rules out any second connection.
- **I2.** Reap releases ownership. Checked by reachability of the negation:
  `NOT found` against the spec.
- **I3.** At most one live owner per identity. Checked the same way: `NOT
  found` against the spec, `FOUND` against
  `connection_lease_reaping_no_release_buggy.tex`.
- **I4.** Reconnect inherits nothing special. Checked structurally: `Connect`
  never reads `owner` or another connection's `identity`.
- **I5.** Leaving the registry is the same event as releasing ownership,
  however triggered. Checked in two parts: the I2 reachability goal (`NOT found`
  against the spec; `FOUND` against `connection_lease_reaping_destructive_read_buggy.tex`
  and `connection_lease_reaping_no_release_buggy.tex`) plus the structural fact
  that `Read` is `\Xi ConnReg` and so cannot change `registered`. The timed reap
  is `Depart`'s predicate with one added guard conjunct, so it needs no separate
  argument.
- **I6.** A live writer keeps its ownership. Checked by reachability of a goal
  that adds `transport(c) = tup` to I5's formula: `NOT found` against the spec;
  `FOUND` against `connection_lease_reaping_self_reap_buggy.tex`, a minimal
  witness through `Connect`; `LeaseLapse`; `Claim`.
- **I7.** Departure clears the full cascade, however triggered. Checked by
  reachability of the negation, scoped to a connection not currently inside its
  own `TimedReapBegin`/`TimedReapEnd` window: `NOT found` against the spec;
  `FOUND` against `connection_lease_reaping_cascade_incomplete_buggy.tex`.
- **No cross-operation race among the three departure triggers.**
  `TimedReapBegin`, `Depart`, and `Claim`'s embedded sweep compute the same
  postcondition on `registered` and `owner` wherever more than one is enabled
  on the same connection, so no reachable state has their effects conflict:
  whichever fires first disables the others' guard on that connection
  (`c? \in registered` fails once any one has removed it).
- **Deadlock-freedom and the lock nesting.** `Connect` and `Renew` run under
  the store lock, so they nest the registry lock inside it, the order every
  other path already uses. `cascadeFor`, the model's stand-in for the store
  lock's single critical section, is acquired by exactly one operation
  (`TimedReapBegin`) and released by exactly one (`TimedReapEnd`, always
  enabled the moment `TimedReapBegin` has run), so it cannot take part in a
  lock-acquisition cycle with itself. The full `-model_check` at
  `DEFAULT_SETSIZE 2` finds no deadlock.
- **The reconnect-races-reap hazard.** Not an invariant but a regression
  witness: `FOUND` against `connection_lease_reaping_reconnect_race_buggy.tex`,
  which differs from the spec only in `Connect`/`Renew` omitting the
  `cascadeFor = {}` guard; `NOT found` against the spec.

Re-run `fuzz` and the `probcli` goal checks in
`docs/specs/connection_lease_reaping.tex`'s Verification and Fidelity sections
whenever `hub_clients.py`, `client_session.py`, `session_lease.py`,
`owner_tracker.py`, `owner.py`, `client_lifecycle.py`, `departure_cascade.py`,
`lease_reap_sweep.py`, `hub_display.py`'s `apply`, `hub.py`'s `on_disconnect`,
`inbox.py`'s `ensure_writer`/`drop_session`, `lifecycle.py`'s
`disconnect_connection`, or `session_cleanup.py` change.
