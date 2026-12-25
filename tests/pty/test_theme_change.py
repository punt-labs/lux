"""What programs hear as Displays declare and change their theme."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

pytest.importorskip("pyghostty")

from punt_lux.terminal.colours import TerminalColours
from punt_lux.terminal.snapshot import restore_binary, tracked_terminal
from punt_lux.terminal.snapshot_encoding import SnapshotEncoding
from tests.pty.theme_rig import (
    BLACK,
    DARK_NOTICE,
    LIGHT_NOTICE,
    LIGHT_RED,
    TELL_ME,
    WHITE,
    ThemeRig,
)


@pytest.fixture
def rig() -> Iterator[ThemeRig]:
    built = ThemeRig()
    yield built
    built.close()


def test_a_declared_light_reaches_a_session_that_asked_to_be_told(
    rig: ThemeRig,
) -> None:
    process = rig.program(TELL_ME)
    rig.declare(rig.display(), "light")
    assert process.written == [LIGHT_NOTICE]
    assert rig.asked_background(process) == WHITE


def test_the_same_theme_again_sends_nothing(rig: ThemeRig) -> None:
    process = rig.program(TELL_ME)
    display = rig.display()
    rig.declare(display, "light")
    rig.declare(display, "light")
    assert process.written == [LIGHT_NOTICE]


def test_a_reconnect_with_the_same_theme_sends_nothing(rig: ThemeRig) -> None:
    process = rig.program(TELL_ME)
    first = rig.display()
    rig.declare(first, "light")
    rig.drop(first)
    rig.declare(rig.display(), "light")
    assert process.written == [LIGHT_NOTICE]


def test_a_choice_made_while_the_link_was_down_arrives_on_reconnect(
    rig: ThemeRig,
) -> None:
    process = rig.program(TELL_ME)
    first = rig.display()
    rig.declare(first, "light")
    rig.drop(first)
    rig.declare(rig.display(), "dark")
    assert process.written == [LIGHT_NOTICE, DARK_NOTICE]


def test_a_later_choice_is_told_once(rig: ThemeRig) -> None:
    process = rig.program(TELL_ME)
    display = rig.display()
    rig.declare(display, "dark")
    assert process.written == []
    rig.declare(display, "light")
    assert process.written == [LIGHT_NOTICE]


def test_a_program_that_did_not_ask_is_not_written_to(rig: ThemeRig) -> None:
    process = rig.program()
    rig.declare(rig.display(), "light")
    assert process.written == []
    assert rig.asked_background(process) == WHITE


def test_a_program_that_asks_to_be_told_late_reads_the_new_theme(
    rig: ThemeRig,
) -> None:
    process = rig.program()
    rig.declare(rig.display(), "light")
    rig.says(process, TELL_ME)
    assert process.written == []
    assert rig.asked_background(process) == WHITE


def test_a_session_started_after_a_declaration_starts_in_it(rig: ThemeRig) -> None:
    display = rig.display()
    rig.declare(display, "light")
    process = rig.start(display)
    assert rig.asked_background(process) == WHITE


def test_an_ended_program_is_not_written_to(rig: ThemeRig) -> None:
    process = rig.program(TELL_ME)
    process.exit(1)
    rig.says(process, b"")
    rig.declare(rig.display(), "light")
    assert process.written == []


def test_a_program_that_refuses_input_does_not_cost_the_display_its_link(
    rig: ThemeRig,
) -> None:
    broken = rig.program(TELL_ME)
    sound = rig.program(TELL_ME)
    broken.refuse_write = True
    display = rig.display()
    rig.declare(display, "light")
    assert sound.written == [LIGHT_NOTICE]
    assert not display.peer.closed


def test_a_programs_own_colour_survives_a_change(rig: ThemeRig) -> None:
    process = rig.program(b"\x1b]11;rgb:1212/3434/5656\x07")
    display = rig.display()
    rig.declare(display, "light")
    assert rig.asked_background(process) == b"\x1b]11;rgb:1212/3434/5656\x07"
    rig.says(process, b"\x1b]111\x07")
    assert rig.asked_background(process) == WHITE


@pytest.mark.parametrize("encoding", list(SnapshotEncoding))
def test_a_snapshot_cut_in_light_installs_no_override(
    encoding: SnapshotEncoding,
) -> None:
    source = tracked_terminal(80, 24)
    TerminalColours.light().install(source)
    data = encoding.serialize(source)
    if encoding is SnapshotEncoding.BINARY:
        view = restore_binary(data)
    else:
        view = tracked_terminal(80, 24)
        view.feed(data)
    TerminalColours.dark().install(view)
    replies: list[bytes] = []
    view.on_reply(replies.append)
    view.feed(b"\x1b]11;?\x07")
    assert replies == [BLACK]


@pytest.mark.parametrize(
    ("query", "answer"),
    [
        (b"\x1b]10;?\x07", b"\x1b]10;rgb:1111/1111/1111\x07"),
        (b"\x1b]4;1;?\x07", LIGHT_RED),
    ],
    ids=["foreground", "palette"],
)
def test_a_change_reaches_the_foreground_and_the_palette(
    rig: ThemeRig, query: bytes, answer: bytes
) -> None:
    process = rig.program()
    display = rig.display()
    rig.declare(display, "dark")
    dark = rig.asked(process, query)
    rig.declare(display, "light")
    assert rig.asked(process, query) == answer != dark
