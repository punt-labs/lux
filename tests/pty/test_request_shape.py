"""A retry token names one request: its label, launcher and size."""

from __future__ import annotations

import pytest

from punt_lux.pty.request_shape import RequestShape
from punt_lux.pty.session_refusal import SessionRejectedError
from punt_lux.wire.stream.new_request import NewRequest


def test_the_shape_is_what_the_request_asks_apart_from_its_id_and_token() -> None:
    shape = RequestShape.of(NewRequest(7, "build", "sh", 100, 30, "abc"))
    assert shape == RequestShape("build", "sh", 100, 30)
    assert shape == RequestShape.of(NewRequest(9, "build", "sh", 100, 30, "xyz"))


def test_a_repeat_of_the_same_request_is_accepted() -> None:
    shape = RequestShape("build", "", 80, 24)
    shape.require_repeat_of(RequestShape("build", "", 80, 24))


@pytest.mark.parametrize(
    "other",
    [
        RequestShape("other", "", 80, 24),
        RequestShape("build", "sh", 80, 24),
        RequestShape("build", "", 100, 24),
        RequestShape("build", "", 80, 30),
    ],
)
def test_a_repeat_that_asks_for_anything_else_is_rejected(other: RequestShape) -> None:
    with pytest.raises(SessionRejectedError, match="different request"):
        other.require_repeat_of(RequestShape("build", "", 80, 24))
