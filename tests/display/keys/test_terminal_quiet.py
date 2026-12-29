"""Which keys terminals are kept from, with a real ImGui keyboard."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Self, final

import pytest
from imgui_bundle import imgui

from punt_lux.display.keys.chord import Chord
from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.keys.terminal_quiet import TerminalQuiet


@final
class _Screen:
    """A terminal panel and a name field, as TerminalQuiet sees them."""

    is_open: bool
    is_awaiting_release: bool
    is_naming: bool
    has_focus: bool
    quiet: TerminalQuiet

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.is_open = self.is_awaiting_release = self.is_naming = False
        self.has_focus = False
        self.quiet = TerminalQuiet(self, self)
        return self

    def frame(
        self,
        *,
        down: tuple[imgui.Key, ...] = (),
        up: tuple[imgui.Key, ...] = (),
        chord: bool = False,
    ) -> None:
        """Run one frame in which ``down`` go down and ``up`` come up."""
        io = imgui.get_io()
        for key in down:
            io.add_key_event(key, True)
        for key in up:
            io.add_key_event(key, False)
        io.delta_time = 1 / 60
        imgui.new_frame()
        KeyClaims.shared().begin_frame()
        if chord:  # the dispatch acted on one this frame
            KeyClaims.shared().claim(Chord.lux("Return"))
        self.quiet.run()
        imgui.render()

    @staticmethod
    def withheld(key: imgui.Key) -> bool:
        return not list(KeyClaims.shared().unwithheld({key.value: 0}))


@pytest.fixture
def screen() -> Iterator[_Screen]:
    created = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.display_size = imgui.ImVec2(800, 600)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield _Screen()
    KeyClaims.shared().begin_frame()
    imgui.destroy_context(created)


def test_every_key_is_held_while_a_name_is_typed(screen: _Screen) -> None:
    screen.is_naming = True

    screen.frame()

    assert KeyClaims.shared().any_claimed


def test_nothing_is_held_without_a_field(screen: _Screen) -> None:
    screen.frame(down=(imgui.Key.a,))

    assert not KeyClaims.shared().any_claimed
    assert not screen.withheld(imgui.Key.a)


@pytest.mark.parametrize("closing", [imgui.Key.enter, imgui.Key.escape])
def test_the_closing_key_is_withheld_until_it_is_up(
    screen: _Screen, closing: imgui.Key
) -> None:
    screen.is_naming = True
    screen.frame(down=(closing,))
    screen.is_naming = False

    screen.frame()
    held_down = screen.withheld(closing)
    screen.frame(up=(closing,))
    screen.frame()

    assert (held_down, screen.withheld(closing)) == (True, False)


def test_a_chords_key_is_withheld_until_it_is_up(screen: _Screen) -> None:
    screen.frame(down=(imgui.Key.enter,), chord=True)
    screen.frame()
    held_down = screen.withheld(imgui.Key.enter)

    screen.frame(up=(imgui.Key.enter,))
    screen.frame()

    assert (held_down, screen.withheld(imgui.Key.enter)) == (True, False)


def test_naming_while_the_panels_keys_drain_loses_neither_hold(
    screen: _Screen,
) -> None:
    screen.frame(down=(imgui.Key.enter,), chord=True)
    screen.is_naming = True
    screen.frame(down=(imgui.Key.escape,))
    while_open = screen.withheld(imgui.Key.enter), KeyClaims.shared().any_claimed
    screen.is_naming = False

    screen.frame()

    assert while_open == (True, True)
    assert screen.withheld(imgui.Key.enter)
    assert screen.withheld(imgui.Key.escape)


def test_keys_the_focused_panel_reads_are_marked_as_its_own(screen: _Screen) -> None:
    screen.has_focus = True

    screen.frame(down=(imgui.Key.down_arrow,))

    assert KeyClaims.shared().is_panel_read
    assert not KeyClaims.shared().any_claimed


@final
class _Panel:
    has_focus: bool = True


def test_the_escape_that_shuts_a_focused_panel_is_withheld_until_it_is_up(
    screen: _Screen,
) -> None:
    panel = _Panel()
    screen.quiet = TerminalQuiet(screen, screen, (panel,))

    screen.frame(down=(imgui.Key.escape,))
    assert screen.withheld(imgui.Key.escape)

    panel.has_focus = False
    screen.frame()
    assert screen.withheld(imgui.Key.escape)

    screen.frame(up=(imgui.Key.escape,))
    screen.frame()
    assert not screen.withheld(imgui.Key.escape)


def test_escape_without_a_focused_panel_is_the_terminals(screen: _Screen) -> None:
    panel = _Panel()
    panel.has_focus = False
    screen.quiet = TerminalQuiet(screen, screen, (panel,))

    screen.frame(down=(imgui.Key.escape,))

    assert not screen.withheld(imgui.Key.escape)

