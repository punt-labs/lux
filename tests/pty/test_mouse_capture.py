"""Program-owned pointer capture survives leaving the rendered terminal."""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

pytest.importorskip("pyghostty")

from imgui_bundle import ImVec2, imgui

from punt_lux.display.live_context import LiveContext
from punt_lux.display.terminal.buffer import TerminalBuffer
from punt_lux.display.terminal.input import MouseFrame
from punt_lux.display.terminal.painter import CellGrid, Painter
from punt_lux.display.terminal.view import TerminalView


def _bare_context(cls: type[LiveContext]) -> LiveContext:
    return object.__new__(cls)


@pytest.fixture
def pointer(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    io = SimpleNamespace(
        key_shift=False,
        key_ctrl=False,
        key_super=False,
        key_alt=False,
        config_mac_osx_behaviors=False,
        mouse_wheel=0,
    )
    state = SimpleNamespace(
        hovered=True,
        clicked=set(),
        released=set(),
        pos=ImVec2(25, 25),
        io=io,
    )

    def clicked(button: int) -> bool:
        return button in state.clicked

    def released(button: int) -> bool:
        return button in state.released

    monkeypatch.setattr(imgui, "get_io", lambda: io)
    monkeypatch.setattr(imgui, "get_mouse_pos", lambda: state.pos)
    monkeypatch.setattr(imgui, "is_mouse_clicked", clicked)
    monkeypatch.setattr(imgui, "is_mouse_released", released)
    monkeypatch.setattr(imgui, "is_window_hovered", lambda: state.hovered)
    monkeypatch.setattr(imgui, "is_window_focused", lambda: False)
    monkeypatch.setattr(imgui, "set_window_focus", Mock())
    monkeypatch.setattr(
        LiveContext,
        "__new__",
        _bare_context,  # no ImGui context here
    )
    monkeypatch.setattr(LiveContext, "focus_is_on_root_of_current", False)
    monkeypatch.setattr(imgui, "get_cursor_screen_pos", lambda: ImVec2(0, 0))
    monkeypatch.setattr(imgui, "get_content_region_avail", lambda: ImVec2(200, 40))
    monkeypatch.setattr(imgui, "dummy", Mock())
    monkeypatch.setattr(Painter, "paint", Mock())
    monkeypatch.setattr(
        CellGrid, "for_current_font", Mock(return_value=CellGrid(ImVec2(0, 0), 10, 10))
    )
    return state


@pytest.fixture
def terminal() -> Iterator[tuple[TerminalView, TerminalBuffer, list[bytes]]]:
    sent: list[bytes] = []
    view = TerminalView(20, 4)
    view._on_input = sent.append
    buffer = view._buffer
    view.feed(b"\x1b[?1002h\x1b[?1006h")
    try:
        yield view, buffer, sent
    finally:
        view.close()


@pytest.mark.parametrize("shift", [False, True])
def test_release_outside_hover_reaches_program(
    pointer: SimpleNamespace,
    terminal: tuple[TerminalView, TerminalBuffer, list[bytes]],
    shift: bool,
) -> None:
    view, buffer, sent = terminal
    pointer.clicked = {imgui.MouseButton_.left}
    view.render()
    assert bool(buffer.input.mouse_captured)
    assert sent[0] == b"\x1b[<0;3;3M"
    sent.clear()
    pointer.clicked = set()
    pointer.released = {imgui.MouseButton_.left}
    pointer.hovered = False
    pointer.io.key_shift = shift
    pointer.io.mouse_wheel = 3
    pointer.clicked = {imgui.MouseButton_.right}
    pointer.pos = ImVec2(-50, 600)
    view.render()
    assert not bool(buffer.input.mouse_captured)
    assert sent == [b"\x1b[<4;1;4m" if shift else b"\x1b[<0;1;4m"]
    sent.clear()
    pointer.released = set()
    with patch.object(buffer.input, "poll_mouse") as poll:
        view.render()
    poll.assert_not_called()
    assert sent == []


@pytest.mark.parametrize(
    ("pixels", "frame", "expected"),
    [
        (
            True,
            MouseFrame(588, 654, CellGrid(ImVec2(), 8, 17), 144, 44),
            b"\x1b[<0;589;616M",
        ),
        (True, MouseFrame(0, 0, CellGrid(ImVec2(), 8, 17), 144, 44), b"\x1b[<0;1;1M"),
        (
            True,
            MouseFrame(191.9, 81.5, CellGrid(ImVec2(), 9.6, 20.4), 20, 4),
            b"\x1b[<0;160;64M",
        ),
        (
            False,
            MouseFrame(153.1, 78, CellGrid(ImVec2(), 9.6, 20.4), 20, 4),
            b"\x1b[<0;16;4M",
        ),
        (
            False,
            MouseFrame(188, 80, CellGrid(ImVec2(), 9.6, 20.4), 20, 4),
            b"\x1b[<0;20;4M",
        ),
    ],
)
def test_program_mouse_matches_the_painted_cell(
    pointer: SimpleNamespace,
    terminal: tuple[TerminalView, TerminalBuffer, list[bytes]],
    *,
    pixels: bool,
    frame: MouseFrame,
    expected: bytes,
) -> None:
    view, buffer, sent = terminal
    if pixels:
        view.feed(b"\x1b[?1016h")
    pointer.clicked = {imgui.MouseButton_.left}
    buffer.input.poll_mouse(frame)
    assert sent[0] == expected


def test_pixel_position_matches_in_band_size_report(
    pointer: SimpleNamespace,
    terminal: tuple[TerminalView, TerminalBuffer, list[bytes]],
) -> None:
    view, buffer, sent = terminal
    replies: list[bytes] = []
    buffer.term.on_reply(replies.append)
    view.feed(b"\x1b[?2048h\x1b[?1016h")
    buffer.resize(144, 44)
    assert replies[-1] == b"\x1b[48;44;144;704;1152t"
    pointer.clicked = {imgui.MouseButton_.left}
    frame = MouseFrame(588, 654, CellGrid(ImVec2(), 8, 17), 144, 44)
    buffer.input.poll_mouse(frame)
    assert sent[0] == b"\x1b[<0;589;616M"
    pointer.clicked = set()
    pointer.released = {imgui.MouseButton_.left}
    buffer.input.poll_mouse(frame)
    assert sent[-1] == b"\x1b[<0;589;616m"


def test_pixel_motion_inside_one_cell_reaches_a_tracking_program(
    pointer: SimpleNamespace,
    terminal: tuple[TerminalView, TerminalBuffer, list[bytes]],
) -> None:
    view, buffer, sent = terminal
    view.feed(b"\x1b[?1003h\x1b[?1016h")
    for x in (2, 3, 3):
        buffer.input.poll_mouse(MouseFrame(x, 1, CellGrid(ImVec2(), 8, 16), 20, 4))
    assert sent == [b"\x1b[<35;3;2M", b"\x1b[<35;4;2M"]


def test_cell_motion_and_click_agree_at_fractional_boundary(
    pointer: SimpleNamespace,
    terminal: tuple[TerminalView, TerminalBuffer, list[bytes]],
) -> None:
    view, buffer, sent = terminal
    view.feed(b"\x1b[?1003h")
    for x in (41, 42):
        buffer.input.poll_mouse(MouseFrame(x, 1, CellGrid(ImVec2(), 8.4, 16), 20, 4))
    assert sent == [b"\x1b[<35;5;1M", b"\x1b[<35;6;1M"]


@pytest.mark.parametrize(
    ("pixels", "expected"), [(False, b"\x1b[<0;2;2M"), (True, b"\x1b[<0;9;17M")]
)
def test_click_uses_the_painted_edge_on_a_dense_screen(
    pointer: SimpleNamespace,
    terminal: tuple[TerminalView, TerminalBuffer, list[bytes]],
    monkeypatch: pytest.MonkeyPatch,
    *,
    pixels: bool,
    expected: bytes,
) -> None:
    view, _, sent = terminal
    if pixels:
        view.feed(b"\x1b[?1016h")
    grid = CellGrid(ImVec2(0, 0), 9.2, 17.2, 2)
    monkeypatch.setattr(CellGrid, "for_current_font", Mock(return_value=grid))
    pointer.pos = grid.on_pixel(1, 1)
    pointer.clicked = {imgui.MouseButton_.left}
    view.render()
    assert sent[0] == expected
    assert grid.cell_at(pointer.pos.x, pointer.pos.y, 20, 4) == (1, 1)


@pytest.mark.parametrize(
    ("grid", "position"),
    [
        (CellGrid(ImVec2(), 9.6, 20.4), ImVec2(191, 81)),
        (CellGrid(ImVec2(), 9.6, 20.4), ImVec2(500, 500)),
        (CellGrid(ImVec2(), 7, 14), ImVec2(139, 55)),
        (CellGrid(ImVec2(), 7, 14), ImVec2(500, 500)),
        (CellGrid(ImVec2(), 3.5, 7, 2), ImVec2(69.5, 27.5)),
    ],
)
def test_last_painted_pixel_reaches_last_virtual_pixel(
    pointer: SimpleNamespace,
    grid: CellGrid,
    position: ImVec2,
    terminal: tuple[TerminalView, TerminalBuffer, list[bytes]],
) -> None:
    view, buffer, sent = terminal
    view.feed(b"\x1b[?1016h")
    pointer.pos = position
    pointer.clicked = {imgui.MouseButton_.left}
    buffer.input.poll_mouse(MouseFrame.at_pointer(grid, (20, 4)))
    assert sent[0] == b"\x1b[<0;160;64M"


def test_capture_retained_until_all_program_buttons_release(
    pointer: SimpleNamespace,
    terminal: tuple[TerminalView, TerminalBuffer, list[bytes]],
) -> None:
    view, buffer, sent = terminal
    pointer.clicked = {imgui.MouseButton_.left, imgui.MouseButton_.right}
    view.render()
    pointer.hovered = False
    pointer.clicked = set()
    pointer.released = {imgui.MouseButton_.left}
    view.render()
    assert bool(buffer.input.mouse_captured)
    pointer.released = {imgui.MouseButton_.right}
    view.render()
    assert not bool(buffer.input.mouse_captured)
    assert sent[-1].endswith(b"m")


def test_unowned_click_outside_hover_does_not_capture(
    pointer: SimpleNamespace,
    terminal: tuple[TerminalView, TerminalBuffer, list[bytes]],
) -> None:
    view, buffer, sent = terminal
    pointer.hovered = False
    pointer.clicked = {imgui.MouseButton_.left}
    view.render()
    assert not bool(buffer.input.mouse_captured)
    assert sent == []


@pytest.mark.parametrize(
    ("position", "expected"),
    [
        (ImVec2(-10, -20), (0, 0)),
        (ImVec2(500, 500), (199, 39)),
        (ImVec2(25, 25), (25, 25)),
    ],
)
def test_program_coordinates_clamp_to_grid(
    pointer: SimpleNamespace, position: ImVec2, expected: tuple[int, int]
) -> None:
    pointer.pos = position
    frame = MouseFrame.at_pointer(CellGrid(ImVec2(0, 0), 10, 10), (20, 4))
    assert (frame.x, frame.y) == expected
