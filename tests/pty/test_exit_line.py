"""The exit line reads plainly whatever state the program left the terminal in."""

from __future__ import annotations

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.launcher import Launcher
from punt_lux.pty.program_watch import ProgramWatch
from punt_lux.pty.session import TerminalSession
from punt_lux.pty.session_name import SessionName
from punt_lux.pty.session_spec import SessionSpec
from punt_lux.terminal.ffi import Terminal
from punt_lux.terminal.ffi_snapshot import active_screen_vt
from punt_lux.terminal.snapshot import restore_binary
from punt_lux.wire.stream.new_request import NewRequest
from tests.pty.fake_process import FakeProcess

NOTICE = "[process exited: status 1]"


def _screen_after(leftover: bytes, cols: int = 80) -> Terminal:
    """Return the screen of a launcher that printed, left ``leftover`` and failed."""
    process = FakeProcess(output=[b"building\r\n" + leftover])
    spec = SessionSpec(
        "t0.1",
        NewRequest(1, "", launcher="Build", cols=cols),
        Launcher("Build", "make"),
    )
    session = TerminalSession(
        spec, process, ProgramWatch(process, SessionName("Build"))
    )
    session.pump()
    process.exit(1)
    session.pump()
    return restore_binary(session.capture().data)


def _notice_style(term: Terminal) -> bytes:
    """Return what the screen's paint sets on the exit line before its text."""
    return active_screen_vt(term).split(b"[process")[0].rsplit(b"\n", 1)[1]


@pytest.mark.parametrize(
    "leftover",
    [b"\x1b(0", b"\x1b)0\x0e"],
    ids=["line-drawing", "shifted-to-line-drawing"],
)
def test_the_exit_line_is_text_after_a_line_drawing_character_set(
    leftover: bytes,
) -> None:
    assert NOTICE in _screen_after(leftover).text()


@pytest.mark.parametrize(
    "leftover",
    [b"\x1b[8m", b"\x1b[31;41m", b"\x1b[7m"],
    ids=["conceal", "red-on-red", "inverse"],
)
def test_the_exit_line_carries_none_of_the_programs_attributes(
    leftover: bytes,
) -> None:
    assert _notice_style(_screen_after(leftover)) == _notice_style(_screen_after(b""))


@pytest.mark.parametrize("mode", [9, 1000, 1002, 1003])
def test_no_mouse_reporting_is_left_on(mode: int) -> None:
    term = _screen_after(f"\x1b[?{mode}h\x1b[?1006h".encode())

    assert not term.get("mouse_tracking", "bool")


def test_output_left_in_the_alternate_screen_stays_on_screen() -> None:
    term = _screen_after(b"\x1b[?1049h\x1b[HTraceback: boom\r\n")

    assert "Traceback: boom" in term.text()
    assert NOTICE in term.text()


def test_the_exit_line_leaves_no_half_row_behind_it() -> None:
    drawing = "".join(
        f"\x1b[{n};1Hrow {n}: a full-screen drawing line" for n in (1, 2, 3, 4)
    )
    term = _screen_after(f"\x1b[?1049h\x1b[H{drawing}\x1b[2;1H".encode())

    rows = [row.rstrip() for row in term.text().splitlines()]

    assert rows[:4] == [
        "row 1: a full-screen drawing line",
        "row 2: a full-screen drawing line",
        NOTICE,
        "row 4: a full-screen drawing line",
    ]


@pytest.mark.parametrize("cols", range(20, 41))
def test_the_exit_line_is_whole_at_any_width(cols: int) -> None:
    # A narrow terminal wraps the line, so it is read across its rows.
    shown = "".join(_screen_after(b"", cols).text().split())

    assert "".join(NOTICE.split()) in shown


def test_a_held_screen_shows_no_cursor() -> None:
    assert not _screen_after(b"\x1b[?25h").get("cursor_visible", "bool")
