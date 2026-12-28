"""A theme the display takes on repaints its terminals, shells untouched."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from punt_lux.display.connection.arrivals import ThemeArrived
from punt_lux.display.handoff import Handoff
from punt_lux.display.render_loop import RenderLoop
from punt_lux.display.terminal.legible_text import LegibleText
from punt_lux.display.terminal.remote_pool import RemotePool
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.display.terminal.view import TerminalView
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.style_writer import ImGuiStyleWriter
from punt_lux.display.window_settings import WindowSettings
from punt_lux.terminal.snapshot import tracked_terminal
from punt_lux.terminal.snapshot_encoding import SnapshotEncoding
from punt_lux.wire.model import ThemeMessage
from punt_lux.wire.model.identity import HubId
from tests.display.connection.connection_harness import HUB


def test_an_open_terminal_turns_white_with_light(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ImGuiStyleWriter, "write", MagicMock())
    monkeypatch.setattr(
        WindowSettings, "_glfw_window", staticmethod(lambda: MagicMock())
    )
    loop = RenderLoop("/tmp/test-lux-theme.sock")
    loop._settings.start()
    view = RemoteSessions.get("shell-1").view
    view.feed(b"$ ")
    view.state.update()

    loop._intake.apply(
        ThemeArrived(HubId("hub-a.invalid", 1), ThemeMessage(theme="light"))
    )
    view.state.update()

    assert view.state.bg == (255, 255, 255)
    assert max(view.state.fg) < 0x60


def test_rows_already_painted_are_repainted_for_the_new_background() -> None:
    view = TerminalView()
    view.feed(b"\x1b[31mnamed\x1b[0m \x1b[38;2;1;2;3mdirect\x1b[0m \x1b[38;5;208mcube")
    view.state.update()
    white = LuxTheme.light().terminal

    view.wear(white)
    view.state.update()

    named, direct, cube = view.state.rows[0].runs
    assert named.fg == white.ansi[1]
    assert direct.fg == (1, 2, 3)
    # The orange reads on black and not on white, so it darkens with the theme.
    assert cube.fg == LegibleText.colour_for((255, 135, 0), white.background)
    assert cube.fg != (255, 135, 0)


def test_a_colour_the_program_set_itself_survives_a_theme_change() -> None:
    view = TerminalView()
    view.feed(b"\x1b]11;#102030\x07\x1b]12;#405060\x07")

    view.wear(LuxTheme.light().terminal)
    view.state.update()

    assert view.state.bg == (0x10, 0x20, 0x30)
    assert view.state.cursor.colour == (0x40, 0x50, 0x60)


def test_a_terminal_opened_after_the_change_wears_it() -> None:
    pool = RemotePool(Handoff.detached(), HUB)
    white = LuxTheme.light().terminal
    pool.wear("light")

    view = pool.get("shell-2").view
    view.state.update()

    assert view.state.bg == white.background


@pytest.mark.parametrize("encoding", SnapshotEncoding, ids=str)
@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_a_screen_copy_wears_the_theme(
    encoding: SnapshotEncoding, theme: LuxTheme
) -> None:
    source = tracked_terminal(80, 24)
    source.feed(b"\x1b[31mred\x1b[0m")
    view = TerminalView()
    view.adopt(encoding.restore(encoding.serialize(source), 80, 24))

    view.wear(theme.terminal)
    view.state.update()

    assert view.state.rows[0].runs[0].fg == theme.terminal.ansi[1]
