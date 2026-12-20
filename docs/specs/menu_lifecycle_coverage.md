# Agent-Menu Lifecycle: Model-Check Result and Test-Partition Coverage

Companion to `docs/specs/menu_lifecycle.tex`, following the format of
`docs/specs/connection_lease_reaping_coverage.md`. The model is the merge gate for
three concurrency and lifecycle defect classes in the agent menu path, and the
partitions below are the contract their tests cover.

## Why this model exists

The agent-menu click path enqueues onto an existing inbox, the departure
cascade prunes the menu registry, and `set_menu` stores a bar after an
admit-liveness check. Each is a concurrency or stateful-lifecycle question of
the class the repository's z-spec policy makes model-checking mandatory for,
and the same class recurs across the delivery, the departure, and the store
paths:

- **D1, the enqueue must be atomic with departure.** `offer` reads the queue
  and puts under one hold of `_inboxes_lock`. If the read and the put were
  separate, a `drop_session` between them would land the put in an orphan and
  `offer` would return `True`, so `MenuEventRouter.deliver` would report
  `"delivered"` for a click no `recv()` will drain: a false-positive delivery,
  the click silently lost.
- **D2, every departure trigger prunes the menu registry.** The registry's
  prune is a departure sink (`MenuDepartureSink` in `operations/menus.py`,
  presented to the lifecycle by `operations/facade.py`) that
  `MenuArming.admit` arms for the owner, so
  the graceful disconnect and the lease-lapse sweep (`LeaseReapSweep` →
  `ClientLifecycle.depart_lapsed` → the cascade) both run it. A prune wired to
  only one trigger leaves a timer-reaped owner's bar in the registry.
- **D3, the admit check and the store are one step.** `MenuArming.admit`
  renews, arms, and checks the caller live-and-identified, and
  `HubMenuRegistry.set_menus` records the bar. They run inside one hold of the
  Hub store's write lock (`MenuOperations`' `write_lock`), so a departure
  cannot land between them and store a bar for an owner that has already left.

The model refines `docs/specs/connection_lease_reaping.tex`'s departure cascade:
`DepartGraceful` and `DepartLapsed` sweep the **menu registry** and the
**inbox** as cascade legs, exactly as that model sweeps scene ownership,
subscriptions, and the writer binding. MO (below) is that model's "leaving the
registry is one event, however triggered" applied to a further cascade leg.

## The invariants, and how they are checked

Both properties are kept **out** of the state schema (a safety invariant placed
in the state invariant is enforced as a guard on every successor, silently
disabling the operation that would break it). Each is checked by the
reachability of its **negation**: `NOT found` against the spec means the
invariant holds on every reachable state; `FOUND` against a fidelity control
means the control reproduces the defect.

- **M1: no false-positive delivery (orphan put).**
  `¬(reported = ddelivered ∧ lost = fset)`. A click reported delivered is not
  sitting in a queue that was already gone at put time. **`NOT found`** against
  `menu_lifecycle.tex` at `DEFAULT_SETSIZE 3`, with no deadlock. **`FOUND`**
  against `menu_lifecycle_d1_buggy.tex`.
- **M1b: no live-recipient loss (offer-then-drop discards).**
  `¬(lostLive = fset)`. A menu event put onto a live inbox that a departure
  then tears down is never lost to a connection still in the registry: the
  discard only ever strikes an already-departed recipient. The base model's
  atomic `MenuDeliver` abstracts this window away, so it is proved in the
  companion refinement `menu_lifecycle_delivery.tex`, which adds a `pending`
  token, a `Drain`, and a two-phase departure (registry discard, then inbox
  teardown, the order `ClientLifecycle.depart` uses). **`NOT found`** against
  `menu_lifecycle_delivery.tex` at `DEFAULT_SETSIZE 3`, with no deadlock.
  **`FOUND`** against `menu_lifecycle_delivery_reorder_buggy.tex` (cascade legs
  reversed). A stale-read delivery landing in the doomed-but-present inbox of an
  already-deregistered connection is reachable and benign:
  `Connect(c); Arm(c); DepartRegistry(c); MenuDeliver(c)` reaches
  `c ∈ pending ∩ hasInbox ∧ c ∉ registered ∧ departPhase = tinbox`, and the
  subsequent `DepartInbox(c)` discards it with `lostLive = fclear`.
- **MO: menu-ownership integrity.**
  `¬∃ c: c ∈ menuOwner ∧ c ∉ registered`, i.e. `menuOwner ⊆ registered`. No
  session owns a bar unless it is live. **`NOT found`** against
  `menu_lifecycle.tex`. **`FOUND`** against both `menu_lifecycle_d2_buggy.tex`
  and `menu_lifecycle_d3_buggy.tex`.
- **Positive outcomes reachable** (the invariants are not vacuous):
  `reported = ddelivered ∧ lost = fclear` **FOUND**;
  `∃ c: c ∈ menuOwner ∧ c ∈ registered` **FOUND**; `reported = dgone`
  **FOUND**, all against `menu_lifecycle.tex`.
- **Deadlock-freedom and the structural state invariant.** Full `-model_check`
  over the reachable state space: no deadlock and every operation covered, at
  `DEFAULT_SETSIZE 3`, for the spec and for each control.

### Isolation of the fidelity controls

Each control differs from the spec in exactly one operation and violates
exactly one invariant:

| Control | Differs in | M1 negation | MO negation |
|---|---|---|---|
| `menu_lifecycle_d1_buggy.tex` | `MenuDeliver` → `OfferBegin*`/`OfferEnd` (offer split) | **FOUND** | `NOT found` |
| `menu_lifecycle_d2_buggy.tex` | `DepartLapsed` drops the `menuOwner` sweep | `NOT found` | **FOUND** |
| `menu_lifecycle_d3_buggy.tex` | `SetMenu` → `SetMenuAdmit`/`SetMenuStore` (admit/store split) | `NOT found` | **FOUND** |

The delivery refinement carries its own control for the M1b window:

| Control | Differs in | M1b negation (`lostLive = fset`) |
|---|---|---|
| `menu_lifecycle_delivery_reorder_buggy.tex` | departure legs run in the wrong order: `DepartInboxFirst` (inbox teardown) before `DepartRegistryAfter` (registry discard) | **FOUND** |

Against `menu_lifecycle_delivery.tex` the same goal is `NOT found`. The control
shows that the discard-before-cascade order (`ClientLifecycle.depart` runs the
registry discard before `_cascade.run`, which reaches `inbox.drop_session`,
under one `StoreLock` hold) is load-bearing: reverse it and a
delivered-but-undrained click is lost to a still-live recipient.

The witness traces are the ones named in the spec's Fidelity section: D1,
`OfferBeginPresent(c); DepartGraceful(c); OfferEnd`; D2,
`Connect(c); Identify(c); SetMenu(c); LeaseLapse(c); DepartLapsed(c)`; D3,
`Connect(c); Identify(c); SetMenuAdmit(c); DepartGraceful(c); SetMenuStore`.
ProB's search order is not obliged to return the identical trace on every run;
the `FOUND`/`NOT found` verdict is what the gate checks.

## Locks and their order

D1 and D2 use no new lock and no new order:

- **D1.** `offer`'s lookup and put run under one hold of `_inboxes_lock`.
  `MenuEventRouter.deliver`'s live-set read (client-registry lock, released)
  followed by `offer` (`_inboxes_lock`) is the order `CallbackRouter.route`
  already uses.
- **D2.** The menu prune is one more sink on the `DepartureCascade`, which runs
  under `StoreLock` on every departure path.

D3 nests two locks. The admit-liveness check and the `set_menus` store fall
under one `StoreLock` hold, so the menu registry's own lock
(`HubMenuRegistry._lock`) is acquired **inside** `StoreLock`: the order
**`StoreLock` → `HubMenuRegistry._lock`**. This is deadlock-free because the
departure cascade's menu sink also fires under `StoreLock` and then takes the
menu lock. Both the store path and the departure path acquire the two locks in
the same order, so the acquisition graph has edges in one direction only, and a
cycle needs two.

## What the model constrains in the code

| Defect class | Code | What the model requires |
|---|---|---|
| **D1** | `src/punt_lux/hub/inbox.py` (`offer`, the writer closure) | Hold `_inboxes_lock` across both the lookup and the put. A present inbox receives the put atomically (`True`); an absent one returns `False` (`provider_gone`). |
| **D2** | `src/punt_lux/operations/menus.py` (`MenuDepartureSink`), armed at admit by `src/punt_lux/operations/menu_arming.py`, fired by `src/punt_lux/hub/client_lifecycle.py` and `departure_cascade.py` | Arm the registry prune as a `DepartureSink` when the owner is admitted, so it fires from `depart` and from `depart_lapsed` alike, under `StoreLock`, and marks the menu bar dirty so the replicator re-pushes. |
| **D3** | `src/punt_lux/operations/menus.py` (`set_menu`) | Run the admit-liveness check and the `set_menus` store inside one hold of the Hub store's write lock, and push after release. |

## Operation partitions and their tests

Each row names a behaviour and the tests that exercise it. A cell that says
"none" is a gap: no test exercises that behaviour in isolation today.

| Partition | Meaning | Covering test |
|---|---|---|
| **MD1 (deliver to live, D1 happy)** | a click for a live session with a live inbox lands on that inbox and is reported delivered | `tests/wire/model/test_menu_event.py::test_deliver_lands_the_event_on_a_live_session_with_an_inbox` |
| **MD2 (offer atomic, D1)** | the put runs with `_inboxes_lock` held, so a `drop_session` cannot interleave between the lookup and the put | `tests/wire/model/test_inbox.py::test_offer_puts_under_the_inboxes_lock`; the writer's put under the same lock: `tests/wire/model/test_inbox.py::test_writer_puts_under_the_inboxes_lock` |
| MD3 (provider gone, live check) | a click for a session gone from the live set is `provider_gone`, not delivered | `tests/wire/model/test_menu_event.py::test_deliver_refuses_a_session_gone_from_the_live_set`; through the dispatch: `tests/wire/model/test_hub_interaction_dispatch.py::test_a_departed_agent_menu_click_is_not_delivered_and_repushes` |
| MD4 (provider gone, no inbox) | a click for a live session with no inbox (never armed, or already dropped) is `provider_gone`, not delivered, and `offer` never resurrects an inbox | `tests/wire/model/test_menu_event.py::test_deliver_refuses_a_live_session_with_no_inbox`; `tests/wire/model/test_inbox.py::test_offer_on_a_dropped_session_does_not_resurrect_an_inbox` |
| MD5 (offer-then-drop discards, benign) | a click delivered onto a live inbox that a departure then tears down is lost only when its recipient has already departed, and the departed owner's bar is re-pushed by the departure cascade, not the click path | `tests/wire/model/test_menu_departure_cascade.py::test_a_lease_lapse_departure_marks_the_menu_bar_for_re_push`; `tests/wire/model/test_hub_interaction_dispatch.py::test_a_departed_agent_menu_click_is_not_delivered_and_repushes` (proved by `menu_lifecycle_delivery.tex` M1b) |
| **MW1 (all triggers withdraw, D2)** | a session's bar leaves the menu registry on the lease-lapse timed sweep, with no other departure leg involved | `tests/wire/model/test_menu_departure_cascade.py::test_a_lease_lapse_departure_withdraws_the_sessions_menu`; an owner that keeps renewing keeps its bar: `tests/wire/model/test_menu_departure_cascade.py::test_a_renewing_menu_owner_keeps_its_bar_across_reap_opportunities` |
| MW2 (graceful withdraw) | `ClientLifecycle.depart` prunes the departing session's bar in the same step it removes it from the registry | the prune itself: `tests/wire/model/test_menu_registry.py::test_drop_session_prunes_the_bar`; the graceful trigger through the cascade: none in isolation |
| MW3 (departed bar never renders) | `wire_snapshot` and `menu_bar` filter to the live set, so a stale bar never renders even before the prune | `tests/wire/model/test_menu_registry.py::test_a_departed_session_bar_leaves_the_live_composition` |
| **MS1 (no store for a departed owner, D3)** | the admit gate and the registry store run under one hold of the write lock, and a refused admit stores nothing | `tests/operations/test_menu_operations.py::test_set_menu_holds_the_write_lock_across_admit_and_store`; `tests/operations/test_menu_operations.py::test_set_menu_does_not_store_when_admit_refuses_under_the_lock` |
| MS2 (admitted store) | a live, identified session's `set_menu` records its bar under it | `tests/operations/test_menu_operations.py::test_set_menu_writes_the_registry_and_pushes_via_the_replicator` |
| MS3 (anonymous refused) | an unidentified (or unregistered) session's `set_menu` is refused; nothing armed, nothing stored | `tests/operations/test_menu_operations.py::test_set_menu_refuses_an_anonymous_session` |
| MO1 (ownership integrity, invariant) | the registry holds no bar for a session absent from the live set | `tests/wire/model/test_menu_departure_cascade.py::test_a_lease_lapse_departure_withdraws_the_sessions_menu` (asserts the owner map is empty after the sweep); the interleavings are covered by the model-check only |
| MC1 (one sink per registry and replicator) | composing the menu operations twice over one registry and replicator binds one departure sink, so a departure runs the prune once | `tests/operations/test_menu_sink_composed_once.py::test_two_compositions_with_a_session_armed_between_fire_one_sink` |
| DL1 (deadlock-freedom) | the set/deliver/depart state machine has no reachable dead state | covered by `probcli -model_check` on this spec; no unit-test counterpart |

Partitions in **bold** are the direct regression requirement for D1 (MD2), D2
(MW1), and D3 (MS1). A suite that covers MD1, MW2, and MS2 (the happy paths)
but not MD2, MW1, and MS1 looks complete and still misses all three defect
classes.

## When to re-run

Re-run `fuzz` and the `probcli` goal checks for both `docs/specs/menu_lifecycle.tex`
(M1 orphan-put, MO) and its companion `docs/specs/menu_lifecycle_delivery.tex` (M1b
live-recipient loss) whenever `inbox.py`'s `offer`/`drop_session`/
`ensure_writer`, `menu_registry.py`'s `set_menus`/`drop_session`,
`menu_event.py`'s `MenuEventRouter.deliver`, `operations/menus.py`'s
`set_menu`, `operations/menu_arming.py`'s `admit`, `client_lifecycle.py`'s
`depart`/`depart_lapsed`, or `departure_cascade.py` change.
