"""Every short history of a frame, then a resize by Lux, against the written rule."""

from __future__ import annotations

from itertools import count, product
from typing import TYPE_CHECKING, Literal, Self, final, get_args

import pytest
from imgui_bundle import imgui

from punt_lux.wire.model.geometry import Rect
from tests.display.hung_edges_model import HungEdgesModel, Way
from tests.display.test_font_refit_real_imgui import (
    _LOG,
    _ONE_INCH,
    _TABLE,
    _TEXT,
    _Desk,
    _picture,
    desk,
    pixels_per_inch,
    start,
    textures,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator
    from pathlib import Path

    from _pytest.mark.structures import ParameterSet

    from tests.display.images.painted_picture import FakeTextures

__all__ = ["desk", "pixels_per_inch", "start", "textures"]

type _Drag = Literal["inside", "left", "right", "top", "bottom"]
type _Refit = Literal["font", "swap"]
type _Event = Literal[_Drag, _Refit, "grow", "shrink", "narrow", "enlarge", "restart"]
type _Start = Literal["table", "picture"]

_DRAGS: tuple[_Drag, ...] = get_args(_Drag.__value__)
_REFITS: tuple[_Refit, ...] = get_args(_Refit.__value__)
_EVENTS: tuple[_Event, ...] = (
    *_DRAGS,
    *_REFITS,
    "grow",
    "shrink",
    "narrow",
    "enlarge",
    "restart",
)
_CONTENTS = ((_TEXT,), (_TEXT, _TABLE), (_TEXT, _TABLE, _LOG))
_WINDOWS = ((700.0, 560.0), (1000.0, 800.0), (1300.0, 1000.0))
_SETTLED = 12  # passes: more than a refit takes


@final
class _ImpossibleError(Exception):
    """The event cannot happen to the frame as it is."""


@final
class _History:
    """One frame, what happens to it, and the rule's view of it."""

    _start: Callable[[], _Desk]
    _folder: Path
    _name: str  # its own: the saved layout remembers the frames before it
    _desk: _Desk
    _rule: HungEdgesModel
    _content: int
    _window: int
    _is_picture: bool
    _picture: tuple[int, int]
    _is_placed: bool

    def __new__(
        cls, start: Callable[[], _Desk], folder: Path, name: str, opened: _Start
    ) -> Self:
        self = super().__new__(cls)
        self._start = start
        self._folder = folder
        self._name = name
        self._rule = HungEdgesModel()
        self._content, self._window = 1, 1
        self._is_picture = opened == "picture"
        self._picture = (160, 120) if self._is_picture else (1600, 1000)
        self._is_placed = False
        self._open(13.0)
        return self

    def _open(self, points: float) -> None:
        self._desk = self._start()
        io = imgui.get_io()
        # A drop over ImGui's own headless debug window would dock the frame.
        io.config_docking_with_shift = True
        io.mouse_double_click_time = 0.0  # drags follow each other in a few passes
        io.display_size = imgui.ImVec2(*_WINDOWS[self._window])
        self._desk.paint(3)
        if self._desk.font.points != points:
            self._desk.take(points)
        self._show()

    def _show(self) -> None:
        elements = _CONTENTS[self._content]
        if self._is_picture:
            elements = (_picture(self._folder, *self._picture),)
        self._desk.display.show_wire(self._name, *elements, title="Report")
        self._desk.paint(_SETTLED)

    @property
    def frame(self) -> Rect:
        window = self._desk.display.frame_window(self._name)
        size = window.size
        return Rect(window.pos.x, window.pos.y, size.x, size.y)

    @property
    def area(self) -> Rect:
        return self._desk.display.layout._dock.area_above(imgui.get_main_viewport())

    def happen(self, event: _Event) -> None:
        """Do ``event`` and check the frame against the rule.

        Raises:
            _ImpossibleError: The event cannot happen to the frame as it is.
        """
        before, area = self.frame, self.area
        match event:
            case "inside" | "left" | "right" | "top" | "bottom":
                self._drag(event)
                self._rule.user_put(self.frame, self.area)
                self._is_placed = True
                return
            case "font":
                self._change_font()
            case "swap":
                self._is_picture = not self._is_picture
                self._show()
                self._picture = (1600, 1000)
            case "grow" | "shrink":
                self._change_content(1 if event == "grow" else -1)
                grew = self.frame.height - before.height
                assert grew > 0 if event == "grow" else grew < 0, (before, self.frame)
                if self._is_placed:
                    assert (self.frame.x, self.frame.y) == (before.x, before.y)
            case "narrow" | "enlarge":
                self._change_window(1 if event == "enlarge" else -1)
            case "restart":
                self._open(self._desk.font.points)
                self._rule.layout_gave_back()
        if event in ("font", "swap", "restart"):
            self._check_refit(before, area)
        self._rule.seen(self.frame, self.area)

    def _check_refit(self, before: Rect, area: Rect) -> None:
        """Check the frame moved only in a way the user had not hung it."""
        now, room = self.frame, self.area
        ways: tuple[Way, ...] = get_args(Way.__value__)
        for way in ways:
            at, extent = HungEdgesModel.span(way, now)
            _, space = HungEdgesModel.span(way, room)
            if not self._rule.is_hung(way):
                is_inside = HungEdgesModel.is_inside(way, now, room)
                assert is_inside or extent > space, (way, before, now, room)
                continue
            put = HungEdgesModel.span(way, before)[0]
            if way == "down":  # a taller menu bar covers no more than before
                put = max(put, room.y - max(0.0, area.y - before.y))
            assert at == self._in_sight(way, put, extent), (way, before, now, room)

    @staticmethod
    def _in_sight(way: Way, at: float, extent: float) -> float:
        """Return ``at``, or where ImGui stops a window that would leave the screen."""
        view, style = imgui.get_main_viewport(), imgui.get_style()
        pad = style.display_window_padding
        if way == "across":
            start, end, kept = view.work_pos.x, view.work_size.x, pad.x
        else:
            start, end, kept = view.work_pos.y, view.work_size.y, pad.y
        return max(start + kept - extent, min(at, start + end - kept))

    def _drag(self, to: _Drag) -> None:
        """Drag the frame by its title: well inside, or far over one edge.

        It hangs far enough left for ImGui to pull it back were it any smaller,
        and little enough right and down for a later event to bring it inside.
        """
        frame, area = self.frame, self.area
        x, y = frame.x, frame.y
        right, bottom = area.x + area.width, area.y + area.height
        seen = min(130.0, frame.width - 30.0)
        match to:
            case "inside":
                x = right - frame.width - 20.0
                y = bottom - frame.height - 20.0
                if x < area.x or y < area.y:
                    raise _ImpossibleError
            case "left":
                x = area.x + seen - frame.width
            case "right":
                x = right - round(0.6 * frame.width)
            case "top":
                y = area.y - 10.0
            case "bottom":
                y = bottom - max(60, round(0.4 * frame.height))
        grip = self._grip()
        io = imgui.get_io()
        io.add_mouse_button_event(0, True)
        self._desk.paint(2)
        io.add_mouse_pos_event(grip[0] + x - frame.x, grip[1] + y - frame.y)
        self._desk.paint(3)
        io.add_mouse_button_event(0, False)
        self._desk.paint(3)
        assert (self.frame.x, self.frame.y) == (x, y), (to, frame, self.frame)

    def _grip(self) -> tuple[float, float]:
        """Point at a part of the title bar in sight and clear of its buttons."""
        frame, area = self.frame, self.area
        band = imgui.get_frame_height()
        top = max(frame.y, area.y)
        x = max(frame.x, area.x) + 6.0
        y = (top + frame.y + band) / 2.0
        clear = frame.x + frame.width - 3.5 * band
        if x > min(clear, area.x + area.width) or not top < y < area.y + area.height:
            raise _ImpossibleError
        imgui.get_io().add_mouse_pos_event(x, y)
        self._desk.paint(2)
        return x, y

    def _change_font(self) -> None:
        self._desk.take(17.0 if self._desk.font.points == 13.0 else 13.0)

    def _change_content(self, step: int) -> None:
        if self._is_picture or not 0 <= self._content + step < len(_CONTENTS):
            raise _ImpossibleError
        self._content += step
        self._show()

    def _change_window(self, step: int) -> None:
        if not 0 <= self._window + step < len(_WINDOWS):
            raise _ImpossibleError
        old = _WINDOWS[self._window]
        self._window += step
        new = _WINDOWS[self._window]
        for part in (0.25, 0.5, 0.75, 1.0):  # as a hand on the corner does
            imgui.get_io().display_size = imgui.ImVec2(
                old[0] + (new[0] - old[0]) * part, old[1] + (new[1] - old[1]) * part
            )
            self._desk.paint(1)
        self._desk.paint(_SETTLED)


@final
class _Sequences:
    """Histories run one after another, each on a Display of its own."""

    _start: Callable[[], _Desk]
    _folder: Path
    _names: Iterator[int]
    ran: int
    wrong: list[str]

    def __new__(cls, start: Callable[[], _Desk], folder: Path) -> Self:
        self = super().__new__(cls)
        self._start, self._folder = start, folder
        self._names = count()
        self.ran, self.wrong = 0, []
        return self

    def run(self, opened: _Start, events: tuple[_Event, ...]) -> None:
        """Run one history, noting it if the frame ever breaks the rule."""
        done: list[_Event] = []
        try:
            history = _History(
                self._start, self._folder, f"frame-{next(self._names)}", opened
            )
            for event in events:
                done.append(event)
                history.happen(event)
        except _ImpossibleError:
            return
        except AssertionError as broken:
            why = str(broken).partition("\n")[0]
            self.wrong.append(f"{opened} > {' > '.join(done)}: {why}")
        self.ran += 1


_OPENED = pytest.mark.parametrize("opened", get_args(_Start.__value__))
_QUICK: frozenset[tuple[_Start | _Drag, _Refit]] = frozenset(
    {
        ("table", "font"),
        ("inside", "font"),
        ("left", "font"),
        ("right", "swap"),
        ("bottom", "swap"),
    }
)


def _pairs(firsts: Iterable[_Start | _Drag]) -> list[ParameterSet]:
    """Pair each with both refits, all but a quick few of them marked slow."""
    return [
        pytest.param(
            *pair, id="-".join(pair), marks=[] if pair in _QUICK else pytest.mark.slow
        )
        for pair in product(firsts, _REFITS)
    ]


@_ONE_INCH
@pytest.mark.parametrize(("opened", "refit"), _pairs(get_args(_Start.__value__)))
def test_a_refit_keeps_the_rule_after_any_one_event(
    start: Callable[[], _Desk],
    textures: FakeTextures,
    tmp_path: Path,
    opened: _Start,
    refit: _Refit,
) -> None:
    sequences = _Sequences(start, tmp_path)
    for event in _EVENTS:
        sequences.run(opened, (event, refit))

    assert sequences.wrong == []
    assert sequences.ran >= len(_EVENTS) - 4


@_ONE_INCH
@pytest.mark.parametrize(("drag", "last"), _pairs(_DRAGS))
def test_a_refit_keeps_the_rule_after_a_drag_and_any_event(
    start: Callable[[], _Desk],
    textures: FakeTextures,
    tmp_path: Path,
    drag: _Drag,
    last: _Refit,
) -> None:
    sequences = _Sequences(start, tmp_path)
    for event in _EVENTS:
        sequences.run("table", (drag, event, last))

    assert sequences.wrong == []
    assert sequences.ran >= len(_EVENTS) - 2


@pytest.mark.slow
@_ONE_INCH
@_OPENED
@pytest.mark.parametrize("last", _REFITS)
@pytest.mark.parametrize("first", _EVENTS)
def test_a_refit_keeps_the_rule_after_any_three_events(
    start: Callable[[], _Desk],
    textures: FakeTextures,
    tmp_path: Path,
    opened: _Start,
    first: _Event,
    last: _Refit,
) -> None:
    # Shorter histories are the starts of these, and checked on the way.
    sequences = _Sequences(start, tmp_path)
    for second, third in product(_EVENTS, repeat=2):
        sequences.run(opened, (first, second, third, last))

    assert sequences.wrong == []
