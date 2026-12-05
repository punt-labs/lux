"""A refused hello holds the redial off for the long interval, however it was worded."""

from __future__ import annotations

from contextlib import AbstractContextManager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from punt_lux.display.terminal.attachment_requests import AttachmentRequests
from punt_lux.display.terminal.hello_refused_error import HelloRefusedError
from punt_lux.display.terminal.redial_policy import RECONNECT_S, RedialPolicy

_CODELESS_REFUSAL = (
    b'{"id":1,"ok":false,"error":"mismatch; restart luxd-pty","retryable":false}'
)
_CODED_REFUSAL = (
    b'{"id":1,"ok":false,"error":"mismatch; restart luxd-pty","code":"rejected",'
    b'"retryable":false}'
)


class _Clock:
    now: float

    def __new__(cls) -> _Clock:
        self = super().__new__(cls)
        self.now = 100.0
        return self


def _policy(
    clock: _Clock,
) -> tuple[RedialPolicy, AbstractContextManager[SimpleNamespace]]:
    patched = patch(
        "punt_lux.display.terminal.redial_policy.time",
        SimpleNamespace(monotonic=lambda: clock.now),
    )
    return RedialPolicy(Path("/nonexistent/pty.sock")), patched


def _refusal_from(wire: bytes) -> Exception:
    requests = AttachmentRequests(lambda _frame: None, lambda _channel: None)
    requests.hello(1)
    with pytest.raises(HelloRefusedError) as refused:
        requests.receive(wire)
    return refused.value


@pytest.mark.parametrize("wire", [_CODELESS_REFUSAL, _CODED_REFUSAL])
def test_a_hello_refusal_takes_the_long_backoff_with_or_without_a_code(
    wire: bytes,
) -> None:
    clock = _Clock()
    policy, patched = _policy(clock)
    with (
        patched,
        patch("punt_lux.display.terminal.redial_policy.TerminalConnection") as dial,
    ):
        policy.failed(_refusal_from(wire), ())
        clock.now += RECONNECT_S * 5
        assert policy.dial() is None  # a short reconnect would have dialled by now
        clock.now += 30
        assert policy.dial() is dial.return_value


def test_any_other_failure_redials_after_the_short_interval() -> None:
    clock = _Clock()
    policy, patched = _policy(clock)
    with (
        patched,
        patch("punt_lux.display.terminal.redial_policy.TerminalConnection") as dial,
    ):
        policy.failed(ConnectionResetError("gone"), ())
        clock.now += RECONNECT_S + 0.5
        assert policy.dial() is dial.return_value
