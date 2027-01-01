# Client Calls: Test-Partition Coverage Audit

Companion to `docs/specs/client_calls.tex` and `docs/specs/client_calls_locks.tex`, the
models of the Hub's typed request to a provider client. Verify with `scripts/models/verify_client_calls_model.sh` (it is part of
`make check-models`).

The implementation is `src/punt_lux/hub/client_calls.py` (`ClientCalls`, the
table of pending calls), `client_lifecycle.py` (the departure and supersession
steps), `service_directory.py` (registrations) and `ws_listen.py` (the listen
reader that matches frames). Tests are under `tests/hub/` unless a path says
otherwise. A cell that says "gap" names a behaviour no test exercises in
isolation.

## Spec operation to code

| Spec operation | Code |
|---|---|
| `OpenConn` | a listen leg completes its handshake; `ClientCalls.open_session` mints the leg's `SessionTicket` |
| `RegisterSvc` | `ClientLifecycle.register_service` → `ServiceDirectory.register`, a store-locked step gated by `push_required` |
| `RegisterRefused` | a registration by a different connection of a held key: `rejected` |
| `Dispatch` | `ClientCalls.enter`: mints the request id, enters the call as pending with its deadline, refuses a provider already at its limit, and returns the `PendingCall` whose `RequestFrame` the provider's writer sends |
| `Serve` | `LuxHubClient`'s request handler (`on_request`) running the handler as its own task |
| `ReplyFrame` | the listen reader (`ws_listen.py`) passing a `ReplyFrame` to `ClientCalls.reply`, matched by request id and session |
| `RefuseFrame` | the listen reader passing a `RefusalFrame` to `ClientCalls.refuse`, matched the same way |
| `Timeout` | `ClientCalls.await_outcome` timing the call out at its deadline (`ClientCalls.DEADLINE_S`) |
| `SessionEnd` | `ClientCalls.end_session`, called by `ClientLifecycle` for disconnect, lease lapse and supersession: it resolves every pending call on the session as lost, and the lifecycle step withdraws the registrations |
| `Supersede` | a newer listen leg of the same client: `SessionEnd` of the old session and the new session's start, one step |

## Invariant partitions

The model proves each over every reachable state of a carrier of two
sessions, two requests and two keys, with a per-provider limit of 1. The test is
the code-level check of the same statement.

| Partition | Statement | Fails in variant | Covering test |
|---|---|---|---|
| C1 | a call leaves pending once; the waiter sees one outcome | none (guarded) | `test_client_calls.py::test_waiting_twice_reports_the_one_outcome`; `test_a_second_frame_for_a_resolved_call_is_dropped`; `test_a_reply_that_arrives_after_the_deadline_does_not_win` |
| C2 | a reply or refusal counts only from the session the request went to | `reply_any_session_buggy` | `test_client_calls.py::test_a_reply_from_another_session_is_dropped_and_the_call_stays_pending` |
| C3 | an outcome removes the entry; a later frame is dropped | none (guarded) | `test_client_calls.py::test_a_frame_for_an_unknown_id_is_dropped`; `test_a_late_reply_cannot_satisfy_a_later_call`; `test_a_reply_after_the_session_ended_is_dropped` |
| C4a | no pending call outlives its session | `session_end_keeps_pending_buggy`, `dispatch_split_buggy` | `test_client_calls.py::test_a_sessions_end_resolves_every_call_on_it_as_lost`; `test_a_request_for_a_session_that_already_ended_is_lost_at_once`; disconnect, supersession and lease lapse each end the leg's calls: `test_client_lifecycle_calls.py::test_a_departure_ends_the_legs_calls`, `::test_a_successor_taking_the_slot_ends_the_displaced_legs_calls`, `::test_the_lease_sweep_ends_the_calls_of_every_lapsed_leg` |
| C4b | nothing is redelivered to a successor | `replay_on_reconnect_buggy` | gap: no test asserts that a successor session receives no `RequestFrame` for a call made before it |
| C4c | a call resolved by a session end or supersession has outcome `lost`, and `lost` arises only that way | `session_end_wrong_outcome_buggy` | `tests/operations/test_service_operations.py::test_a_provider_whose_session_ends_first_is_provider_lost`; `tests/operations/test_service_operations.py::test_a_provider_that_never_answers_is_a_timeout_naming_it` |
| C5 | every pending call has its own deadline started | `no_deadline_buggy` | `test_client_calls.py::test_the_deadline_runs_from_the_send_not_from_the_wait`; `test_a_second_waiter_wakes_when_the_first_times_the_call_out` |
| C6 | no lock is held while waiting; the wake follows the table lock's release | `locks_wait_held_buggy`, `locks_wake_held_buggy` | `test_client_calls.py::test_a_waiter_blocked_in_wait_wakes_when_the_reply_arrives`; `test_a_waiter_blocked_in_wait_wakes_when_its_session_ends` (the end proceeds while a waiter is blocked) |
| R1 | a registration is held by a live session | none (guarded) | `test_client_lifecycle_services.py::test_a_departure_withdraws_the_connections_services`; `::test_the_lease_sweep_withdraws_the_services_of_every_lapsed_connection`; `::test_a_detach_withdraws_the_connections_services` |
| P1 | at most `maxPend` pending per provider (a fixed per-session limit in the code, 1 in the model) | `no_cap_buggy` | `test_client_calls.py::test_the_ninth_pending_call_on_a_session_is_refused_before_it_is_sent`; `test_a_resolved_call_frees_its_slot`; `tests/operations/test_service_operations.py::test_a_busy_provider_is_rejected_and_nothing_is_sent` |
| Lock order | store, then registry, then table; deadlock-free at two and three threads | `locks_inverted_buggy` | `tests/wire/model/test_client_lifecycle_lock_order.py::test_every_registry_write_completes_while_the_store_lock_is_held`; the model-check covers the table lock |
| Lookup and entry | a call holds the registry lock across finding the provider and entering the table | `dispatch_split_buggy` | gap: no test races a session end against a call; `test_client_calls.py::test_a_request_for_a_session_that_already_ended_is_lost_at_once` covers the call that loses the race |

## Reachability (the checks are not vacuous)

The script also shows these reachable in the intact model: a pending call, each
of the four outcomes, a provider at its limit, a refused registration and a
supersession.

## What the model abstracts

- The deadline is a started timer, not a clock. C5 is a per-call state
  invariant: each pending call has its timer started, which enables its own
  `Timeout`. The timer may fire at any later point.
- The per-session limit is scaled to 1 so a carrier of two requests exceeds it.
- A refusal at the front door (no provider, provider busy, caller not
  identified) changes no state and is not an operation. A frame that fails
  the match is dropped and changes nothing; it is not an operation either.
- The environment may send a reply from any live session. The model does not
  say that the honest provider replies only after serving.
- The provider's own daemon exchange, the 256-token memory and the payload cap
  are outside the model: they are below the relay.
- The lock model's wake-up is per thread: a signal or a deadline sets one
  caller's event, and a wait consumes only its own.
