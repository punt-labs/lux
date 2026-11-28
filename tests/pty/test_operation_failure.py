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


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (SessionRejectedError("busy"), ("rejected", False)),
        (SessionNotFoundError("gone"), ("not_found", False)),
        (SessionError("limit"), ("rejected", True)),
        (UnknownSessionError("gone"), ("not_found", True)),
        (ValueError("bad field"), ("invalid_request", False)),
        (OSError("fork failed"), ("fault", True)),
        (RuntimeError("cleanup failed"), ("fault", True)),
    ],
)
def test_the_category_follows_the_exception(
    error: Exception, expected: tuple[str, bool]
) -> None:
    assert OperationFailure.categorize(error) == expected
