"""A daemon exception becomes the code and retry flag the caller acts on."""

from __future__ import annotations

import pytest

from punt_lux.pty.operation_failure import OperationFailure
from punt_lux.pty.session_refusal import (
    SessionError,
    SessionNotFoundError,
    SessionRejectedError,
    UnknownSessionError,
)
from punt_lux.pty.spawn_failure import ProcessLeftBehindError
from punt_lux.wire.stream.control_fields import ControlError
from tests.pty.fake_process import FakeProcess


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (SessionRejectedError("busy"), ("rejected", False)),
        (SessionNotFoundError("gone"), ("not_found", False)),
        (SessionError("limit"), ("rejected", True)),
        (UnknownSessionError("gone"), ("not_found", False)),
        (ControlError("bad field"), ("invalid_request", False)),
        (ValueError("raised after the fork"), ("fault", True)),
        (
            ProcessLeftBehindError(4242, "stuck", FakeProcess(pid=4242)),
            ("fault", False),
        ),
        (OSError("fork failed"), ("fault", True)),
        (RuntimeError("cleanup failed"), ("fault", True)),
    ],
)
def test_the_category_follows_the_exception(
    error: Exception, expected: tuple[str, bool]
) -> None:
    assert OperationFailure.categorize(error) == expected


def test_a_lookalike_is_a_fault_and_its_text_stays_out_of_the_reply() -> None:
    class LookalikeError(Exception):
        @property
        def failure(self) -> tuple[str, bool]:
            return "rejected", False

    assert OperationFailure.categorize(LookalikeError("secret")) == ("fault", True)
