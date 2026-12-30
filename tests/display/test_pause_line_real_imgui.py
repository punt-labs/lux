"""What a paused terminal shows, painted and typed at through real ImGui."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.terminal.input_pauses import InputPauses
from punt_lux.display.terminal.painter import CellGrid
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.theme.palette import Palette, Rgba
from punt_lux.display.theme.worn_palette import WornPalette
from punt_lux.terminal.snapshot import encode_binary, snapshot_version, tracked_terminal
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.stream.frames import Frame, FrameKind
from tests.display.terminal.live_font import kept_font

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

__all__ = ["kept_font"]

_PAUSED = "Typing paused"
_RESUME = "Ctrl+Shift+Space to resume"
_CHORD = "Ctrl+Shift+Space"
_WORDS = (_PAUSED, _RESUME, _CHORD)
_ROWS = 12
_BELOW = 5.0  # pixels left under the last row


def _ink(colour: Rgba) -> int:
    return imgui.get_color_u32(colour.as_tuple())


@final
class _Drawn:
    """A real draw list that also remembers the last frame's text and fills."""

    texts: list[tuple[str, float, float, int]]  # text, left, top, colour
    fills: list[tuple[ImVec2, ImVec2, int]]
    seen: tuple[ImVec2, ImVec2]  # the corners of what is not clipped away
    _real: imgui.ImDrawList

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.texts, self.fills = [], []
        return self

    def over(self, real: imgui.ImDrawList) -> Self:
        self._real = real
        return self

    def __getattr__(self, name: str) -> object:
        return getattr(self._real, name)

    def add_text(self, *args: object) -> None:
        *_, at, colour, text = args if isinstance(args[-1], str) else args[:-1]
        assert isinstance(at, ImVec2)
        assert isinstance(colour, int)
        self.texts.append((str(text), at.x, at.y, colour))
        self._real.add_text(at, colour, str(text))

    def add_rect_filled(self, low: ImVec2, high: ImVec2, colour: int) -> None:
        self.fills.append((low, high, colour))
        self.seen = self._real.get_clip_rect_min(), self._real.get_clip_rect_max()
        self._real.add_rect_filled(low, high, colour)


@final
class _Pane:
    """One terminal that was running before this Display, so it is paused."""

    session: RemoteSession
    sent: list[Frame]
    drawn: _Drawn
    grid: CellGrid
    _size: tuple[int, int]
    _shown: tuple[float, float]  # columns and rows the frame has room for
    _is_at_end: bool  # the frame is scrolled as far as it goes

    def __new__(cls, drawn: _Drawn, cols: int, output: bytes) -> Self:
        self = super().__new__(cls)
        self.sent, self.drawn, self._size = [], drawn, (cols, _ROWS)
        self._shown, self._is_at_end = (0.0, 0.0), False
        pauses = InputPauses().for_hub(HubId("hub.example.com", 1))
        self.session = RemoteSession(
            "t1.1", self.sent.append, host="okinos", pauses=pauses
        )
        self.attach(output)
        self.sent.clear()
        self.frames(6)
        return self

    def attach(self, output: bytes) -> None:
        terminal = tracked_terminal(*self._size)
        terminal.feed(output)
        data = encode_binary(terminal)
        cols, rows = self._size
        self.session.request(1)
        self.session.attached(
            {
                "session": "t1.1",
                "position": 0,
                "cols": cols,
                "rows": rows,
                "snapshot_version": snapshot_version(),
                "format": "binary",
                "size": len(data),
                "channel": 1,
                "ended": False,
                "exit_code": None,
                "age_s": 3600.0,
            }
        )
        self.session.receive(Frame(1, FrameKind.SNAPSHOT, data))

    def frames(self, count: int = 2) -> None:
        for _ in range(count):
            self.drawn.texts.clear()
            self.drawn.fills.clear()
            imgui.get_io().delta_time = 1 / 60
            imgui.new_frame()
            imgui.push_style_var(imgui.StyleVar_.window_padding, ImVec2(0, 0))
            imgui.push_style_var(imgui.StyleVar_.window_border_size, 0.0)
            imgui.push_style_var(imgui.StyleVar_.window_min_size, ImVec2(1, 1))
            imgui.set_next_window_pos(ImVec2(0, 0))
            imgui.set_next_window_size(self._frame())
            flags = imgui.WindowFlags_.no_decoration
            imgui.begin("frame", None, flags | imgui.WindowFlags_.horizontal_scrollbar)
            if self._is_at_end:
                imgui.set_scroll_x(imgui.get_scroll_max_x())
                imgui.set_scroll_y(imgui.get_scroll_max_y())
            self.grid = CellGrid.for_current_font(imgui.get_cursor_screen_pos())
            imgui.set_next_window_focus()
            self.session.render_in_child("terminal", self._room())
            imgui.end()
            imgui.pop_style_var(3)
            imgui.render()

    def show_only(self, cols: float, rows: float, *, at_end: bool = False) -> None:
        """Shrink the frame, not the terminal, to this many cells."""
        self._shown, self._is_at_end = (cols, rows), at_end
        self.frames(4)

    def _frame(self) -> ImVec2:
        cell, room = CellGrid.for_current_font(ImVec2(0, 0)), self._room()
        cols, rows = self._shown
        return ImVec2(cols * cell.cell_w or room.x, rows * cell.cell_h or room.y)

    def _room(self) -> ImVec2:
        """Return the size that just holds the terminal's cells."""
        cell = CellGrid.for_current_font(ImVec2(0, 0))
        cols, rows = self._size
        return ImVec2(cols * cell.cell_w + 1, rows * cell.cell_h + _BELOW)

    def type(self, text: str) -> None:
        for letter in text:
            imgui.get_io().add_input_character(ord(letter))
            self.frames()

    def chord(self) -> None:
        io = imgui.get_io()
        for down in (True, False):
            for key in (imgui.Key.mod_ctrl, imgui.Key.mod_shift, imgui.Key.space):
                io.add_key_event(key, down)
            self.frames(4)

    def output(self, data: bytes) -> None:
        self.session.receive(Frame(1, FrameKind.DATA, data))
        self.frames()

    def line(self) -> dict[str, int]:
        """Return the pause line's words and their colours."""
        return {text: ink for text, _, _, ink in self.drawn.texts if text in _WORDS}

    def place(self) -> list[tuple[str, float, float]]:
        return [(text, x, y) for text, x, y, _ in self.drawn.texts if text in _WORDS]

    def is_in_sight(self) -> bool:
        """Return whether all the line's words are inside what is not clipped."""
        low, high = self.drawn.seen
        return all(
            low.x <= x + 0.01
            and x + len(text) * self.grid.cell_w <= high.x + 0.01
            and low.y <= y + 0.01
            and y + self.grid.cell_h <= high.y + 0.01
            for text, x, y in self.place()
        )

    def rules(self) -> list[int]:
        """Return the colour of every rule drawn across the pane."""
        return [
            ink
            for low, high, ink in self.drawn.fills
            if high.y - low.y <= 2 and high.x - low.x > self.grid.cell_w * 8
        ]

    def row_of_line(self) -> int:
        (_, _, top), *_ = self.place()
        return round((top - self.grid.origin.y) / self.grid.cell_h)

    @property
    def data(self) -> bytes:
        return b"".join(f.payload for f in self.sent if f.kind is FrameKind.DATA)

    @property
    def resizes(self) -> list[Frame]:
        return [f for f in self.sent if f.kind is FrameKind.RESIZE]


@pytest.fixture
def paused(
    monkeypatch: pytest.MonkeyPatch, kept_font: None
) -> Iterator[Callable[..., _Pane]]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.config_mac_osx_behaviors = False
    io.display_size = ImVec2(1280, 800)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    TerminalFont.clear()
    drawn, real = _Drawn(), imgui.get_window_draw_list
    monkeypatch.setattr(imgui, "get_window_draw_list", lambda: drawn.over(real()))
    panes: list[_Pane] = []

    def make(cols: int = 60, output: bytes = b"$ git push orig") -> _Pane:
        panes.append(_Pane(drawn, cols, output))
        return panes[-1]

    yield make
    for pane in panes:
        pane.session.close()
    WornPalette.wear(Palette.dark())
    imgui.destroy_context()


def test_a_paused_terminal_says_so_quietly_on_its_last_row(
    paused: Callable[..., _Pane],
) -> None:
    pane = paused()
    dark = Palette.dark()

    assert pane.line() == {_PAUSED: _ink(dark.warning), _RESUME: _ink(dark.dim)}
    assert pane.rules() == [_ink(dark.hairline)]
    assert pane.row_of_line() == _ROWS - 1


def test_pausing_typing_and_resuming_never_resize_the_program(
    paused: Callable[..., _Pane],
) -> None:
    pane = paused()
    pane.type("ls")
    pane.chord()

    assert pane.resizes == []
    assert pane.session.view.size == (60, _ROWS)
    assert pane.line() == {}


def test_a_dropped_key_brightens_the_line_until_the_terminal_resumes(
    paused: Callable[..., _Pane],
) -> None:
    pane = paused()
    dark, before = Palette.dark(), pane.place()

    pane.type("l")
    pane.frames(120)

    assert pane.data == b""
    assert pane.line() == {_PAUSED: _ink(dark.warning), _RESUME: _ink(dark.text)}
    assert pane.rules() == [_ink(dark.warning)]
    assert pane.place() == before


def test_a_later_pause_for_another_cause_starts_quiet_with_the_same_words(
    paused: Callable[..., _Pane],
) -> None:
    pane = paused()
    pane.type("l")
    pane.chord()
    pane.type("l")  # sent, and still unanswered when the link drops
    assert pane.data == b"l"

    pane.session.disconnected("gone")
    pane.attach(b"$ ")
    pane.frames(4)

    dark = Palette.dark()
    assert pane.line() == {_PAUSED: _ink(dark.warning), _RESUME: _ink(dark.dim)}


def test_the_resume_chord_itself_does_not_brighten_the_line(
    paused: Callable[..., _Pane],
) -> None:
    pane = paused()
    io = imgui.get_io()
    for key in (imgui.Key.mod_ctrl, imgui.Key.mod_shift, imgui.Key.space):
        io.add_key_event(key, True)
        pane.frames(3)

        assert pane.line()[_RESUME] == _ink(Palette.dark().dim)


def test_the_mouse_does_not_brighten_the_line(paused: Callable[..., _Pane]) -> None:
    pane = paused(output=b"\x1b[?1003h\x1b[?1006h$ ")  # a program that tracks it

    for col in (3, 9):
        at = pane.grid.top_left(col, 2)
        imgui.get_io().add_mouse_pos_event(at.x, at.y)
        pane.frames()

    assert pane.line()[_RESUME] == _ink(Palette.dark().dim)


@pytest.mark.parametrize("hide", [b"", b"\x1b[?25l"])
def test_the_line_moves_to_the_top_while_the_cursor_is_on_the_last_row(
    paused: Callable[..., _Pane], hide: bytes
) -> None:
    pane = paused(output=b"\r\n" * (_ROWS - 1) + b"$ git push orig" + hide)
    assert pane.row_of_line() == 0

    pane.output(b"\x1b[H")

    assert pane.row_of_line() == _ROWS - 1


def test_a_theme_chosen_while_paused_is_followed(paused: Callable[..., _Pane]) -> None:
    pane = paused()

    WornPalette.wear(Palette.light())
    pane.frames()

    light = Palette.light()
    assert pane.line() == {_PAUSED: _ink(light.warning), _RESUME: _ink(light.dim)}
    assert pane.rules() == [_ink(light.hairline)]


@pytest.mark.parametrize(
    ("cols", "words"),
    [
        (41, [_PAUSED, _RESUME]),
        (40, [_PAUSED, _CHORD]),
        (31, [_PAUSED, _CHORD]),
        (30, [_RESUME]),
        (26, [_RESUME]),
        (25, [_CHORD]),
        (16, [_CHORD]),
    ],
)
def test_a_narrow_terminal_keeps_the_shortcut_whole(
    paused: Callable[..., _Pane], cols: int, words: list[str]
) -> None:
    pane = paused(cols=cols, output=b"$ ")

    assert [text for text, _, _ in pane.place()] == words
    text, left, _ = pane.place()[-1]
    end = left + len(text) * pane.grid.cell_w
    assert end <= pane.grid.top_left(cols, 0).x + 0.01


@pytest.mark.parametrize(
    ("rows", "at_end", "cursor", "row"),
    [
        (7.4, False, 0, 6),
        (7.0, False, 0, 6),
        (7.4, False, 6, 0),
        (7.4, False, 7, 0),  # the row cut in two under the last whole one
        (7.4, False, 11, 6),  # out of sight
        (7.4, True, 11, 5),
        (7.4, True, 6, 11),
        (7.4, True, 0, 11),
        (1.4, False, 0, 0),  # one row in sight, so there is no other place
    ],
)
def test_the_line_is_in_sight_when_the_terminal_is_taller_than_its_frame(
    paused: Callable[..., _Pane], rows: float, at_end: bool, cursor: int, row: int
) -> None:
    pane = paused(output=b"\x1b[%d;1H$ git push" % (cursor + 1))

    pane.show_only(60, rows, at_end=at_end)

    assert pane.session.view.size == (60, _ROWS)
    assert pane.line().keys() == {_PAUSED, _RESUME}
    assert (pane.row_of_line(), pane.is_in_sight()) == (row, True)


@pytest.mark.parametrize("at_end", [False, True])
@pytest.mark.parametrize(
    ("cols", "words"), [(45.5, [_PAUSED, _RESUME]), (35.5, [_PAUSED, _CHORD])]
)
def test_the_line_is_in_sight_when_the_terminal_is_wider_than_its_frame(
    paused: Callable[..., _Pane], cols: float, words: list[str], at_end: bool
) -> None:
    pane = paused()

    pane.show_only(cols, _ROWS, at_end=at_end)

    assert pane.session.view.size == (60, _ROWS)
    assert [text for text, _, _ in pane.place()] == words
    assert pane.is_in_sight()
