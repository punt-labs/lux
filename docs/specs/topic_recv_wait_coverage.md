# topic_recv wait: model partitions and the tests that cover them

Model: `docs/specs/topic_recv_wait.tex`. Run `scripts/verify_topic_recv_wait_model.sh`
to type-check it, model-check it at set sizes 2 and 3, and replay the four
fidelity variants. Partitions below were derived by hand from the operation
guards (the `z-spec:partition` skill is not available to this worker); each row
names the test that drives it against the real `BoundedInbox`.

| Operation and partition | Test |
|---|---|
| `PublishToQueue` (no wait parked) | `test_subscribe_publish_receive_roundtrip` in `tests/operations/test_pubsub_operations.py` |
| `PublishToWaiter` (a wait parked, event published from a producer thread) | `test_a_parked_wait_returns_the_event_a_producer_thread_publishes` |
| `PublishToWaiter` with a dead loop | `tests/wire/model/test_inbox_queue.py::test_a_waiter_on_a_closed_loop_is_skipped_and_the_message_queued` |
| `WaitTakes` (queue non-empty) | `test_subscribe_publish_receive_roundtrip` |
| `WaitParks` (queue empty, positive bound) | `test_a_parked_wait_returns_the_event_a_producer_thread_publishes` |
| `WaitParks` boundary: zero bound polls | `test_receive_drains_without_blocking` |
| `WaitFindsClosed` | `tests/wire/model/test_inbox_queue.py::test_a_wait_on_a_closed_inbox_raises` |
| `WaitFindsClosed`, session already dropped (no inbox) | `tests/wire/model/test_inbox.py::test_bind_inbox_for_a_session_with_no_inbox_raises_and_creates_none`, `test_a_wait_right_after_its_session_was_dropped_is_told_so` |
| Lapse between calls: no revival | `test_a_receive_never_revives_a_session_that_lapsed_between_calls`, `test_subscribing_again_after_the_session_ended_works` |
| `Close`/cancel drops are logged | `tests/wire/model/test_inbox_queue.py::test_a_message_dropped_by_a_closed_inbox_is_logged_without_its_payload`, `test_an_event_a_cancelled_wait_drops_after_close_is_logged` |
| `Settle` | `test_a_parked_wait_returns_the_event_a_producer_thread_publishes` |
| `Deliver` (the take and the return are one step; no await between) | `test_a_wait_cancelled_after_it_was_handed_an_event_never_loses_it`: blocks a lease renewal after the hand-off, cancels, and finds the event delivered exactly once; `test_a_wait_renews_the_lease_once_before_it_parks` pins the renewal to before the wait |
| `Timeout` | `test_receive_times_out_cleanly_when_nothing_arrives` |
| `Timeout` at the hand-off edge (event handed as the bound passes) | `tests/wire/model/test_inbox_queue.py::test_a_message_handed_to_a_waiter_wins_when_the_bound_has_passed` |
| `CancelParked` then publish (the reported loss) | `test_a_wait_cancelled_before_the_next_publish_leaves_it_for_the_retry`, and over MCP `test_a_cancelled_topic_recv_does_not_take_the_next_event` |
| `CancelHoldingRequeue` | `test_a_wait_cancelled_after_it_was_handed_an_event_gives_the_event_back` |
| `CancelHoldingHandOff` | `test_a_cancelled_wait_hands_its_event_to_the_next_parked_wait` |
| `CancelHoldingClosed` | `tests/wire/model/test_inbox_queue.py::test_a_wait_cancelled_after_close_discards_its_event` |
| `Close` with a parked wait | `test_a_wait_whose_session_ends_is_told_so_not_none`, `tests/wire/model/test_inbox_queue.py::test_close_ends_every_parked_wait` |
| `Close` with a queue | `tests/wire/model/test_inbox_queue.py::test_close_discards_the_queue_and_admits_nothing_after` |
| `Reopen` | `tests/integration/test_disconnect_cascade_drops_inbox.py` (a fresh inbox after `drop_session`) |
| Pool: parked waits hold no thread | `test_parked_waits_do_not_delay_other_calls` |
| Wait bound `RecvWait` | `tests/wire/operations/test_recv_wait.py`, `test_topic_recv_refuses_a_wait_over_the_bound_as_a_tool_error` |

Invariant to test: I1 and I2 are the conservation of every event across the
queue, a holding wait's hand and a returned wait, I3 and I4 the registration of
parked waits, I5 the closed inbox. A passing test that stubbed the inbox would
not cover them; every test above drives the real `BoundedInbox`.
