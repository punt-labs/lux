"""Typing still reaches the terminal after a click on a frame that takes no keys."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import Mock

import imgui_bundle
import pytest
from imgui_bundle import imgui, implot

from punt_lux.display.keys import app_focus
from punt_lux.display.keys.key_claims import KeyClaims
from punt_lux.display.terminal.painter import Painter
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.display.theme.tile_border import TileBorder
from punt_lux.display.tiling.tile_action import MoveToRoom
from punt_lux.wire.stream.frames import FrameKind
from tests.display.real_imgui_popups import RealImguiPopups
from tests.display.test_room_naming_real_imgui import press, type_text

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from punt_lux.wire.stream.frames import Frame

_DOCUMENT: Mapping[str, object] = {
    "kind": "markdown",
    "id": "md",
    "content": "Copy works in terminals. Copy works in documents too.",
}
_TABLE: Mapping[str, object] = {
    "kind": "table",
    "id": "tb",
    "columns": ["Issue", "State"],
    "rows": [["Copy", "Done"], ["Pictures", "In progress"]],
}
_SPECS: dict[str, Mapping[str, object]] = {
    "document": _DOCUMENT,
    "picture": {"kind": "image", "id": "im", "path": __file__},
    "plot": {
        "kind": "plot",
        "id": "pl",
        "series": [{"type": "line", "label": "a", "x": [1, 2], "y": [3, 4]}],
    },
    "button": {"kind": "button", "id": "bt", "label": "Run"},
    "table": _TABLE,
}


class _Desk:
    """A terminal tiled beside one other frame, and every byte it was sent."""

    def __init__(self, display: RealImguiPopups, sent: list[Frame]) -> None:
        self.display = display
        self._sent = sent

    def beside(self, *specs: Mapping[str, object]) -> None:
        """Show ``specs`` beside the terminal, then click back in the terminal."""
        self.display.show_wire("beside", *specs)
        self.display.frames(6)
        self.display.click_in("term", dx=60, dy=60)
        self.typed()

    def typed(self) -> bytes:
        """Return and forget what the terminal has received."""
        data = b"".join(f.payload for f in self._sent if f.kind is FrameKind.DATA)
        self._sent.clear()
        return data

    def hover(self, frame: str, *, dx: float, dy: float) -> None:
        window = self.display.frame_window(frame)
        imgui.get_io().add_mouse_pos_event(window.pos.x + dx, window.pos.y + dy)
        self.display.frames(4)

    def click(self, *, dy: float) -> None:
        """Rest the pointer on the other frame, as a person does, then click."""
        self.hover("beside", dx=40, dy=dy)
        self.display.click_in("beside", dx=40, dy=dy)

    def cursor_is_filled(self) -> bool:
        """Return how the terminal's cursor was painted on the last frame."""
        self.display.frames(1)
        paint = Painter.paint
        assert isinstance(paint, Mock)
        return bool(paint.call_args.kwargs["focused"])

    def select_across(self, *, dx: float, dy: float) -> None:
        """Drag from ``(dx, dy)`` in the other frame to 200 px along."""
        io = imgui.get_io()
        window = self.display.frame_window("beside")
        imgui.set_clipboard_text("")
        self.hover("beside", dx=dx, dy=dy)
        io.add_mouse_button_event(0, True)
        self.display.frames(2)
        io.add_mouse_pos_event(window.pos.x + 200, window.pos.y + dy)
        self.display.frames(2)
        io.add_mouse_button_event(0, False)
        self.display.frames(3)

    def type(self) -> bytes:
        """Type ``ab``, Return and ``c``, and return what the terminal got."""
        type_text(self.display, "ab")
        press(self.display, imgui.Key.enter)
        type_text(self.display, "c")
        return self.typed()

    def chord(self, mod: imgui.Key, key: imgui.Key) -> None:
        io = imgui.get_io()
        io.add_key_event(mod, True)
        io.add_key_event(key, True)
        self.display.frames(3)
        io.add_key_event(key, False)
        io.add_key_event(mod, False)
        self.display.frames(3)


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Desk]:
    monkeypatch.setattr(Painter, "paint", Mock())
    display = RealImguiPopups(monkeypatch)
    implot.create_context()
    rich_md = imgui_bundle.rich_md
    rich_md.initialize_markdown(rich_md.MarkdownOptions())
    rich_md.get_font_loader_function()()
    sent: list[Frame] = []
    session = RemoteSession("shell", sent.append, host="okinos")
    session._phase = RemotePhase.READY  # as after the daemon's snapshot

    def held(_name: str) -> RemoteSession:
        return session

    monkeypatch.setattr(RemoteSessions, "get", held)
    display.show_wire("term", {"kind": "terminal", "id": "t1", "session": "shell"})
    display.frames(6)
    yield _Desk(display, sent)
    KeyClaims.shared().begin_frame()
    session.close()
    imgui_bundle.rich_md.de_initialize_markdown()
    implot.destroy_context()
    display.destroy()


_TYPED = b"ab\rc"


@pytest.mark.parametrize("kind", sorted(_SPECS))
def test_typing_after_a_click_on_it_reaches_the_terminal(
    desk: _Desk, kind: str
) -> None:
    desk.beside(_SPECS[kind])

    desk.click(dy=45)

    assert desk.type() == _TYPED


def test_typing_over_a_table_with_no_search_box_reaches_the_terminal(
    desk: _Desk,
) -> None:
    desk.beside(_TABLE)

    desk.hover("beside", dx=40, dy=45)

    assert desk.type() == _TYPED


def test_a_text_field_clicked_takes_the_typing(desk: _Desk) -> None:
    desk.beside({"kind": "input_text", "id": "in", "label": "search"}, _TABLE)

    desk.click(dy=35)

    assert desk.type() == b""


@pytest.mark.parametrize(
    "key", [imgui.Key.up_arrow, imgui.Key.page_down, imgui.Key.home]
)
def test_a_scrolling_key_stays_with_the_clicked_frame(
    desk: _Desk, key: imgui.Key
) -> None:
    desk.beside(_DOCUMENT)
    desk.click(dy=45)

    press(desk.display, key)

    assert desk.typed() == b""
    assert desk.display.focused_window_name().split("\x1f")[-1].startswith("beside")


_CODE: Mapping[str, object] = {
    "kind": "markdown",
    "id": "code",
    "content": "```sh\nmake release version=1.2.3 now\n```\n",
}
# The code editor keeps its selection by content, so the block to select in is
# not the one the tests with nothing selected click.
_PICKED: Mapping[str, object] = {
    "kind": "markdown",
    "id": "picked",
    "content": "```sh\nmake release version=4.5.6 now\n```\n",
}


@pytest.mark.parametrize(
    ("spec", "dx", "dy", "copied"),
    [(_DOCUMENT, 14, 34, "Copy"), (_PICKED, 50, 34, "release")],
    ids=["document", "code block"],
)
def test_copying_selected_text_sends_the_terminal_nothing(
    desk: _Desk, spec: Mapping[str, object], dx: int, dy: int, copied: str
) -> None:
    desk.beside(spec)
    desk.select_across(dx=dx, dy=dy)

    desk.chord(imgui.Key.mod_ctrl, imgui.Key.c)

    assert desk.typed() == b""
    assert copied in (imgui.get_clipboard_text() or "")


@pytest.mark.parametrize("kind", [*sorted(_SPECS), "code"])
def test_ctrl_c_with_nothing_selected_interrupts_the_terminal(
    desk: _Desk, kind: str
) -> None:
    desk.beside(_CODE if kind == "code" else _SPECS[kind])
    desk.click(dy=45)

    desk.chord(imgui.Key.mod_ctrl, imgui.Key.c)

    assert desk.typed() == b"\x03"


def test_ctrl_a_with_nothing_selected_reaches_the_terminal(desk: _Desk) -> None:
    desk.beside(_DOCUMENT)
    desk.click(dy=45)

    desk.chord(imgui.Key.mod_ctrl, imgui.Key.a)

    assert desk.typed() == b"\x01"


@pytest.mark.parametrize("how", ["hover", "click"])
def test_the_cursor_is_filled_while_typing_would_reach_the_terminal(
    desk: _Desk, how: str
) -> None:
    desk.beside(_DOCUMENT)
    if how == "hover":
        desk.hover("beside", dx=40, dy=45)
    else:
        desk.click(dy=45)

    assert desk.cursor_is_filled()


def test_the_cursor_is_hollow_while_a_text_field_has_the_keys(desk: _Desk) -> None:
    desk.beside({"kind": "input_text", "id": "in", "label": "search"}, _TABLE)

    desk.click(dy=35)

    assert not desk.cursor_is_filled()


def test_the_cursor_is_hollow_while_a_popup_is_open(desk: _Desk) -> None:
    desk.beside(_DOCUMENT)
    desk.click(dy=45)
    desk.display.show_modal("ask", frame="beside")
    desk.display.frames(6)

    assert not desk.cursor_is_filled()


def test_the_tile_that_takes_typing_is_marked_when_another_is_selected(
    desk: _Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    marked: list[str] = []

    paint = TileBorder.paint_mark

    def record(border: TileBorder) -> None:
        window = imgui.internal.get_current_window()
        before = window.draw_list.vtx_buffer.size()
        paint(border)
        if window.draw_list.vtx_buffer.size() > before:
            marked.append(window.name.split("\x1f")[-1])

    monkeypatch.setattr(TileBorder, "paint_mark", record)
    desk.beside(_DOCUMENT)
    desk.display.frames(2)
    marked.clear()
    desk.click(dy=45)
    marked.clear()
    desk.display.frames(1)

    assert [name.startswith("term") for name in marked] == [True]


def test_a_control_chord_that_types_reaches_the_terminal(desk: _Desk) -> None:
    desk.beside(_DOCUMENT)
    desk.click(dy=45)

    desk.chord(imgui.Key.mod_ctrl, imgui.Key.d)

    assert desk.typed() == b"\x04"


@pytest.mark.parametrize("hidden", ["docked", "other room"])
def test_a_terminal_off_screen_is_typed_into_by_nothing(
    desk: _Desk, hidden: str
) -> None:
    desk.beside(_DOCUMENT)
    if hidden == "docked":
        desk.display._server._scenes.minimize("term")
    else:
        desk.display.click_in("term", dx=60, dy=60)
        desk.display.layout.apply(MoveToRoom(2))
    desk.display.frames(6)
    desk.click(dy=45)
    desk.typed()

    assert desk.type() == b""


def test_an_open_popup_keeps_the_typing_from_the_terminal(desk: _Desk) -> None:
    desk.beside(_DOCUMENT)
    desk.click(dy=45)
    desk.display.show_modal("ask", frame="beside")
    desk.display.frames(6)
    desk.typed()

    assert desk.type() == b""


class _Window:
    """A Display window whose focus the test gives and takes."""

    is_active = True

    def __init__(self, _address: int) -> None:
        return

    def is_focused(self) -> bool:
        return type(self).is_active

    def is_current(self) -> bool:
        return True


@pytest.mark.parametrize("where", ["terminal focused", "click left focus elsewhere"])
def test_the_cursor_is_hollow_while_lux_is_not_the_active_window(
    desk: _Desk, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    monkeypatch.setattr(imgui_bundle.hello_imgui, "get_glfw_window_address", lambda: 1)
    monkeypatch.setattr(app_focus, "GlfwWindow", _Window)
    monkeypatch.setattr(app_focus, "_SHARED", app_focus.AppFocus())
    desk.beside(_DOCUMENT)
    if where != "terminal focused":
        desk.click(dy=45)

    monkeypatch.setattr(_Window, "is_active", False)
    assert not desk.cursor_is_filled()

    monkeypatch.setattr(_Window, "is_active", True)
    assert desk.cursor_is_filled()


def test_ctrl_a_then_ctrl_c_copies_a_whole_code_block(desk: _Desk) -> None:
    desk.beside({**_CODE, "content": "```sh\nmake release version=7.8.9 now\n```\n"})
    desk.click(dy=34)
    imgui.set_clipboard_text("")

    desk.chord(imgui.Key.mod_ctrl, imgui.Key.a)
    desk.chord(imgui.Key.mod_ctrl, imgui.Key.c)

    assert desk.typed() == b""
    assert "release" in (imgui.get_clipboard_text() or "")


def test_a_selection_left_in_a_code_block_does_not_hold_ctrl_c(desk: _Desk) -> None:
    block = {**_PICKED, "content": "```sh\nmake release version=2.3.4 now\n```\n"}
    desk.beside(block, _DOCUMENT)
    desk.select_across(dx=50, dy=34)
    desk.click(dy=75)  # the prose below the block, in the same frame

    desk.chord(imgui.Key.mod_ctrl, imgui.Key.c)

    assert desk.typed() == b"\x03"


@pytest.mark.parametrize("why", ["dialog open", "lux not active"])
def test_no_mark_while_typing_would_not_reach_its_tile(
    desk: _Desk, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    monkeypatch.setattr(imgui_bundle.hello_imgui, "get_glfw_window_address", lambda: 1)
    monkeypatch.setattr(app_focus, "GlfwWindow", _Window)
    monkeypatch.setattr(app_focus, "_SHARED", app_focus.AppFocus())
    marked: list[bool] = []
    paint = TileBorder.paint_mark

    def record(border: TileBorder) -> None:
        draw = imgui.internal.get_current_window().draw_list
        before = draw.vtx_buffer.size()
        paint(border)
        marked.append(draw.vtx_buffer.size() > before)

    monkeypatch.setattr(TileBorder, "paint_mark", record)
    desk.beside(_DOCUMENT)
    desk.click(dy=45)
    if why == "dialog open":
        desk.display.show_modal("ask", frame="beside")
    else:
        monkeypatch.setattr(_Window, "is_active", False)
    desk.display.frames(6)
    marked.clear()
    desk.display.frames(1)

    assert marked
    assert not any(marked)


def test_the_focus_is_read_once_for_each_painted_frame(
    desk: _Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk.beside(_DOCUMENT)
    read = Mock(return_value=True)
    monkeypatch.setattr(app_focus.AppFocus, "is_active", read)

    desk.display.frames(5)

    assert read.call_count == 5
