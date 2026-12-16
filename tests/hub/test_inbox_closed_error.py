"""``InboxClosedError`` -- the error a wait gets when its session's inbox closed."""

from __future__ import annotations

import pytest

from punt_lux.hub.inbox_closed_error import InboxClosedError


def test_it_is_a_lookup_error_carrying_its_message() -> None:
    with pytest.raises(LookupError, match="inbox of c is closed"):
        raise InboxClosedError("inbox of c is closed")
