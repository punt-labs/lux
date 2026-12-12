"""ClientCalls — the Hub's table of requests pending on a provider's listen leg.

The rules under test are DES-107 decision 3. A call leaves ``pending`` once (C1);
a reply counts only from the session the request went to (C2); an outcome removes
the entry (C3); a session's end resolves every call on it as lost (C4); a call
reaching its deadline times out (C5); resolution wakes the waiter outside the
table's lock (C6). At most 8 calls are pending per session, and a reply payload
over 256 KiB is a fault.
"""

from __future__ import annotations

import threading
from typing import Self

import pytest

from punt_lux.hub.call_outcomes import (
    Lost,
    ProviderBusyError,
    Refused,
    Replied,
    TimedOut,
)
from punt_lux.hub.client_calls import ClientCalls
from punt_lux.wire.model.messages.relay_frames import RefusalFrame, ReplyFrame


def _calls(deadline_s: float = 5.0) -> ClientCalls:
    return ClientCalls(boot="b1", deadline_s=deadline_s)


def test_a_request_frame_carries_a_fresh_id_and_the_request() -> None:
    calls = _calls()
    ticket = calls.open_session()

    first = calls.enter(ticket, "terminal", "ls", {"x": 1})
    second = calls.enter(ticket, "terminal", "ls", {})

    assert first.frame.request_id == "cb1.1"
    assert second.frame.request_id == "cb1.2"
    assert (first.frame.service, first.frame.operation) == ("terminal", "ls")
    assert first.frame.payload == {"x": 1}


def test_a_reply_from_the_session_resolves_the_call() -> None:
    calls = _calls()
    ticket = calls.open_session()
    call = calls.enter(ticket, "terminal", "ls", {})

    assert calls.reply(ticket, ReplyFrame(request_id="cb1.1", payload={"a": 1}))

    assert call.wait() == Replied({"a": 1})


def test_a_refusal_from_the_session_resolves_the_call() -> None:
    calls = _calls()
    ticket = calls.open_session()
    call = calls.enter(ticket, "terminal", "kill", {})

    resolved = calls.refuse(
        ticket, RefusalFrame(request_id="cb1.1", code="not_found", reason="no id")
    )

    assert resolved
    assert call.wait() == Refused("not_found", "no id")


def test_a_reply_from_another_session_is_dropped_and_the_call_stays_pending() -> None:
    calls = _calls(deadline_s=0.05)
    real = calls.open_session()
    forger = calls.open_session()
    call = calls.enter(real, "terminal", "new", {})

    forged = calls.reply(forger, ReplyFrame(request_id="cb1.1", payload={"forged": 1}))

    assert not forged
    assert call.wait() == TimedOut()


def test_a_second_frame_for_a_resolved_call_is_dropped() -> None:
    calls = _calls()
    ticket = calls.open_session()
    call = calls.enter(ticket, "terminal", "ls", {})
    assert calls.reply(ticket, ReplyFrame(request_id="cb1.1", payload={"a": 1}))

    again = calls.reply(ticket, ReplyFrame(request_id="cb1.1", payload={"a": 2}))
    refused = calls.refuse(
        ticket, RefusalFrame(request_id="cb1.1", code="fault", reason="late")
    )

    assert not again
    assert not refused
    assert call.wait() == Replied({"a": 1})


def test_a_frame_for_an_unknown_id_is_dropped() -> None:
    calls = _calls()
    ticket = calls.open_session()

    assert not calls.reply(ticket, ReplyFrame(request_id="cb1.99", payload={}))


def test_a_late_reply_cannot_satisfy_a_later_call() -> None:
    calls = _calls(deadline_s=0.01)
    ticket = calls.open_session()
    first = calls.enter(ticket, "terminal", "ls", {})
    assert first.wait() == TimedOut()
    second = calls.enter(ticket, "terminal", "ls", {})

    late = calls.reply(ticket, ReplyFrame(request_id="cb1.1", payload={"late": 1}))

    assert not late
    assert calls.reply(ticket, ReplyFrame(request_id="cb1.2", payload={"ok": 1}))
    assert second.wait() == Replied({"ok": 1})


def test_a_sessions_end_resolves_every_call_on_it_as_lost() -> None:
    calls = _calls()
    ended = calls.open_session()
    other = calls.open_session()
    first = calls.enter(ended, "terminal", "ls", {})
    second = calls.enter(ended, "terminal", "new", {})
    kept = calls.enter(other, "terminal", "ls", {})

    lost = calls.end_session(ended)

    assert lost == 2
    assert first.wait() == Lost()
    assert second.wait() == Lost()
    assert calls.reply(other, ReplyFrame(request_id="cb1.3", payload={}))
    assert kept.wait() == Replied({})


def test_a_reply_after_the_session_ended_is_dropped() -> None:
    calls = _calls()
    ticket = calls.open_session()
    call = calls.enter(ticket, "terminal", "ls", {})
    calls.end_session(ticket)

    assert not calls.reply(ticket, ReplyFrame(request_id="cb1.1", payload={}))
    assert call.wait() == Lost()


def test_the_ninth_pending_call_on_a_session_is_refused_before_it_is_sent() -> None:
    calls = _calls()
    ticket = calls.open_session()
    for _ in range(8):
        calls.enter(ticket, "terminal", "ls", {})

    with pytest.raises(ProviderBusyError, match="busy"):
        calls.enter(ticket, "terminal", "ls", {})


def test_a_resolved_call_frees_its_slot() -> None:
    calls = _calls()
    ticket = calls.open_session()
    for _ in range(8):
        calls.enter(ticket, "terminal", "ls", {})
    assert calls.reply(ticket, ReplyFrame(request_id="cb1.1", payload={}))

    calls.enter(ticket, "terminal", "ls", {})


def test_a_reply_over_the_size_cap_is_a_fault() -> None:
    calls = _calls()
    ticket = calls.open_session()
    call = calls.enter(ticket, "terminal", "ls", {})
    huge: dict[str, object] = {"blob": "x" * (256 * 1024 + 1)}

    assert calls.reply(
        ticket,
        ReplyFrame(request_id="cb1.1", payload=huge),
        size=len(ReplyFrame(request_id="cb1.1", payload=huge).model_dump_json()),
    )

    outcome = call.wait()
    assert isinstance(outcome, Refused)
    assert outcome.code == "fault"


def test_a_waiter_blocked_in_wait_wakes_when_the_reply_arrives() -> None:
    calls = _calls()
    ticket = calls.open_session()
    call = calls.enter(ticket, "terminal", "ls", {})
    outcomes: list[object] = []
    waiter = threading.Thread(target=lambda: outcomes.append(call.wait()))
    waiter.start()

    assert calls.reply(ticket, ReplyFrame(request_id="cb1.1", payload={"a": 1}))
    waiter.join(timeout=5)

    assert not waiter.is_alive()
    assert outcomes == [Replied({"a": 1})]


def test_a_waiter_blocked_in_wait_wakes_when_its_session_ends() -> None:
    calls = _calls()
    ticket = calls.open_session()
    call = calls.enter(ticket, "terminal", "ls", {})
    outcomes: list[object] = []
    waiter = threading.Thread(target=lambda: outcomes.append(call.wait()))
    waiter.start()

    calls.end_session(ticket)
    waiter.join(timeout=5)

    assert outcomes == [Lost()]


def test_waiting_twice_reports_the_one_outcome() -> None:
    calls = _calls()
    ticket = calls.open_session()
    call = calls.enter(ticket, "terminal", "ls", {})
    calls.reply(ticket, ReplyFrame(request_id="cb1.1", payload={"a": 1}))

    assert call.wait() == call.wait() == Replied({"a": 1})


class _FakeClock:
    """A clock the test advances, so a deadline is crossed without waiting for it."""

    _now: float
    __slots__ = ("_now",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._now = 0.0
        return self

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


def test_the_deadline_runs_from_the_send_not_from_the_wait() -> None:
    clock = _FakeClock()
    calls = ClientCalls(boot="b1", deadline_s=3600.0, clock=clock)
    ticket = calls.open_session()
    call = calls.enter(ticket, "terminal", "ls", {})
    clock.advance(3601.0)  # the deadline passed before anyone waited
    outcomes: list[object] = []
    waiter = threading.Thread(target=lambda: outcomes.append(call.wait()), daemon=True)

    waiter.start()
    waiter.join(timeout=10)  # a hang guard: a deadline run from the wait takes an hour

    assert outcomes == [TimedOut()]
    assert not calls.reply(
        ticket, ReplyFrame(request_id=call.frame.request_id, payload={})
    )


def test_a_reply_that_arrives_after_the_deadline_does_not_win() -> None:
    clock = _FakeClock()
    calls = ClientCalls(boot="b1", deadline_s=15.0, clock=clock)
    ticket = calls.open_session()
    call = calls.enter(ticket, "terminal", "ls", {})
    clock.advance(16.0)  # past the deadline, before anyone waited

    accepted = calls.reply(
        ticket, ReplyFrame(request_id=call.frame.request_id, payload={"a": 1})
    )

    assert not accepted
    assert call.wait() == TimedOut()


def test_a_request_for_a_session_that_already_ended_is_lost_at_once() -> None:
    calls = _calls()
    ticket = calls.open_session()
    calls.end_session(ticket)

    call = calls.enter(ticket, "terminal", "ls", {})

    assert call.wait() == Lost()


def test_a_second_waiter_wakes_when_the_first_times_the_call_out() -> None:
    calls = _calls(deadline_s=0.05)
    ticket = calls.open_session()
    call = calls.enter(ticket, "terminal", "ls", {})
    outcomes: list[object] = []
    second = threading.Thread(target=lambda: outcomes.append(call.wait()))
    second.start()

    assert call.wait() == TimedOut()
    second.join(timeout=1)

    assert outcomes == [TimedOut()]


def test_a_reply_larger_than_the_cap_by_its_frame_size_is_a_fault() -> None:
    calls = _calls()
    ticket = calls.open_session()
    call = calls.enter(ticket, "terminal", "ls", {})

    resolved = calls.reply(
        ticket,
        ReplyFrame(request_id="cb1.1", payload={"a": 1}),
        size=ClientCalls.MAX_REPLY_BYTES + 1,
    )

    assert resolved
    outcome = call.wait()
    assert isinstance(outcome, Refused)
    assert outcome.code == "fault"


def test_an_abandoned_call_frees_its_session_slot() -> None:
    calls = _calls()
    ticket = calls.open_session()
    held = [
        calls.enter(ticket, "frame", "end", {})
        for _ in range(ClientCalls.PER_SESSION_LIMIT)
    ]
    with pytest.raises(ProviderBusyError):
        calls.enter(ticket, "frame", "end", {})

    held[0].abandon()

    assert not calls.is_pending(held[0].frame.request_id)
    calls.enter(ticket, "frame", "end", {})


def test_an_abandoned_call_reports_that_the_hub_gave_up_waiting() -> None:
    calls = _calls()
    ticket = calls.open_session()
    call = calls.enter(ticket, "frame", "end", {})

    call.abandon()

    assert call.wait() == TimedOut()


def test_a_reply_for_an_abandoned_call_is_dropped() -> None:
    calls = _calls()
    ticket = calls.open_session()
    call = calls.enter(ticket, "frame", "end", {})
    call.abandon()

    assert not calls.reply(ticket, ReplyFrame(request_id="cb1.1", payload={}))


def test_abandoning_a_call_that_has_an_outcome_leaves_it_as_is() -> None:
    calls = _calls()
    ticket = calls.open_session()
    call = calls.enter(ticket, "frame", "end", {})
    calls.reply(ticket, ReplyFrame(request_id="cb1.1", payload={"a": 1}))

    call.abandon()

    assert call.wait() == Replied({"a": 1})
