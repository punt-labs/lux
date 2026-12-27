"""A handed-over screen that will not restore still has its size and place."""

from __future__ import annotations

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.record_fields import RecordFields
from punt_lux.pty.session_screen import SessionScreen
from punt_lux.terminal.snapshot import screen_rows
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


def _screen() -> SessionScreen:
    return SessionScreen.blank(FakeProcess(), 40, 5)


@pytest.mark.parametrize(
    ("head", "tail"),
    [
        (b"\x1b[3", b"1mred\x1b[0m"),
        (b"\x1b]0;ha", b"lf\x07after"),
        (b"caf\xc3", b"\xa9"),
    ],
    ids=["csi", "osc", "utf-8"],
)
def test_a_screen_cut_mid_sequence_can_be_handed_over_again(
    head: bytes, tail: bytes
) -> None:
    whole = _screen()
    whole.feed(head + tail)
    screen = _screen()
    screen.feed(head)

    for _ in range(3):  # each restart finds the program still paused
        screen = SessionScreen.restored(FakeProcess(), RecordFields(screen.record()))
    screen.feed(tail)

    assert not screen.unrestored
    assert screen_rows(screen.io.native) == screen_rows(whole.io.native)
    assert screen.position == whole.position
