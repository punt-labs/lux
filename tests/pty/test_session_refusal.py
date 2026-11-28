"""Each refusal type fixes the category the caller is told."""

from __future__ import annotations

import pytest

from punt_lux.pty.session_refusal import (
    SessionError,
    SessionNotFoundError,
    SessionRefusalError,
    SessionRejectedError,
    UnknownSessionError,
)


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (SessionRejectedError("x"), "rejected"),
        (SessionNotFoundError("x"), "not_found"),
        (SessionError("x"), "rejected"),
        (UnknownSessionError("x"), "not_found"),
    ],
)
def test_a_refusal_names_its_category(
    error: SessionRefusalError | SessionError, code: str
) -> None:
    assert error.code == code
    assert str(error) == "x"


def test_a_session_refusal_is_a_value_error() -> None:
    assert isinstance(SessionRejectedError("x"), SessionRefusalError)
    assert isinstance(SessionRejectedError("x"), ValueError)
