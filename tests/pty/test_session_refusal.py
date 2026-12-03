"""Each refusal type fixes the category the caller is told."""

from __future__ import annotations

import pytest

from punt_lux.pty.coded_failure import CodedFailure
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


@pytest.mark.parametrize(
    ("error", "failure"),
    [
        (SessionRejectedError("x"), ("rejected", False)),
        (SessionNotFoundError("x"), ("not_found", False)),
        (SessionError("x"), ("rejected", True)),
        (UnknownSessionError("x"), ("not_found", False)),
    ],
)
def test_a_refusal_says_whether_to_retry(
    error: SessionRefusalError | SessionError, failure: tuple[str, bool]
) -> None:
    assert error.failure == failure


def test_every_refusal_is_a_coded_failure() -> None:
    assert isinstance(SessionRejectedError("x"), CodedFailure)
    assert isinstance(UnknownSessionError("x"), CodedFailure)
    assert not isinstance(RuntimeError("x"), CodedFailure)
