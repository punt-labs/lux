"""A handed-over screen that will not restore still has its size and place."""

from __future__ import annotations

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.record_fields import RecordFields
from punt_lux.pty.session_screen import SessionScreen
from tests.pty.fake_process import FakeProcess


def test_a_screen_that_will_not_restore_keeps_size_theme_and_position() -> None:
    fields = RecordFields(
        {
            "theme": "light",
            "askers": [],
            "position": 1234,
            "cols": 100,
            "rows": 30,
            "screen": RecordFields.encoded(b"not a snapshot"),
        }
    )

    screen = SessionScreen.restored(FakeProcess(), fields)

    record = screen.record()
    assert (screen.size, screen.position, record["theme"]) == ((100, 30), 1234, "light")
    assert screen.unrestored
