"""Readiness has no event body."""

import pytest
from pydantic import ValidationError

from punt_lux.wire.model.messages.inbox_frame import InboxFrame
from punt_lux.wire.model.messages.listen import ServerFrames


def test_notice_wire_is_minimal_and_strict() -> None:
    notice = InboxFrame(revision=1, pending=True)
    assert ServerFrames.validate_json(notice.model_dump_json()) == notice
    malformed: tuple[dict[str, object], ...] = (
        {"topic": "secret"},
        {"payload": {}},
        {"revision": 0},
        {"pending": 1},
    )
    for extra in malformed:
        with pytest.raises(ValidationError):
            ServerFrames.validate_python({**notice.model_dump(), **extra})
