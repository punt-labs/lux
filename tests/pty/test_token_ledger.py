"""The ledger answers a retried new from the token memory or from the shells held."""

from __future__ import annotations

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.live_sessions import LiveSessions
from punt_lux.pty.process_retirement import ProcessRetirement
from punt_lux.pty.session_refusal import SessionRejectedError
from punt_lux.pty.token_ledger import TokenLedger
from punt_lux.wire.stream.new_request import NewRequest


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
