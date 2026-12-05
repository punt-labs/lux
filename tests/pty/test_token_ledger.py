"""The ledger answers a retried new from the token memory or from the shells held."""

from __future__ import annotations

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.live_sessions import LiveSessions
from punt_lux.pty.process_retirement import ProcessRetirement
from punt_lux.pty.session_refusal import SessionRejectedError
from punt_lux.pty.token_ledger import TokenLedger
from punt_lux.wire.stream.new_request import NewRequest
from tests.pty.fake_process import FakeProcess


def test_a_token_never_admitted_has_no_answer() -> None:
    ledger = TokenLedger(2)
    assert (
        ledger.repeat(NewRequest(1, token="a"), LiveSessions(), ProcessRetirement())
        is None
    )


def test_a_token_admitted_but_never_recorded_is_rejected() -> None:
    ledger = TokenLedger(2)
    request = NewRequest(1, token="a")
    ledger.admit(request).forked(4242)
    with pytest.raises(SessionRejectedError, match="process 4242"):
        ledger.repeat(request, LiveSessions(), ProcessRetirement())


def test_a_ledger_holds_at_least_one_token() -> None:
    with pytest.raises(ValueError, match="at least one entry"):
        TokenLedger(0)


def _held(
    ledger: TokenLedger, request: NewRequest, *, left_behind: bool
) -> ProcessRetirement:
    pending = ProcessRetirement()
    pending.add("t0.1", FakeProcess())
    ledger.remember("t0.1", request, {"t0.1"}, left_behind=left_behind)
    return pending


def test_a_left_behind_process_is_refused_by_its_cause() -> None:
    ledger = TokenLedger(1)
    request = NewRequest(1, token="a")
    pending = _held(ledger, request, left_behind=True)
    with pytest.raises(SessionRejectedError, match="never recorded") as refused:
        ledger.repeat(request, LiveSessions(), pending)
    assert "cannot be ended" not in str(refused.value)


def test_a_process_whose_ending_failed_is_refused_as_unendable() -> None:
    ledger = TokenLedger(1)
    request = NewRequest(1, token="a")
    pending = _held(ledger, request, left_behind=False)
    pending._errors["t0.1"] = OSError("reap failed")
    with pytest.raises(SessionRejectedError, match="cannot be ended"):
        ledger.repeat(request, LiveSessions(), pending)
