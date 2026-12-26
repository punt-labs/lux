"""What the dock bar paints, and which clicks it is entitled to act on.

The bar paints in a bare window of its own and hit-tests the mouse position
instead of using widgets: a click is the bar's only while its window is the one
under the mouse. Extracting the
bar out of the render loop is what made them possible: it now takes its ImGui in,
so a fake stands in for the GL context none of this needs.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Self, cast, final

import pytest

from punt_lux.display.dock_bar import DockBar
from punt_lux.display.replica.address_rendering import AddressRendering
from punt_lux.display.replica.frame import Frame
from punt_lux.display.replica.frame_visibility import FrameVisibility
from punt_lux.display.tiling.room import RoomEntry
from punt_lux.display.tiling.tile_action import MoveToRoom, NameRoom, SwitchRoom
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from punt_lux.display.replica import SceneReplica
    from punt_lux.display.tiling.tile_action import LayoutAction

_VIEWPORT_W = 800.0
_VIEWPORT_H = 600.0
_CHAR_W = 7.0
_TEXT_H = 13.0


@final
class _Vec:
    """A point, standing in for ``ImVec2`` where only the numbers matter."""

    x: float
    y: float
    __slots__ = ("x", "y")

    def __new__(cls, x: float, y: float) -> Self:
        self = super().__new__(cls)
        self.x = x
        self.y = y
        return self


@final
class _DrawList:
    """Record what was painted, so a test can assert the geometry."""

    rects: list[tuple[float, float, float, float]]
    texts: list[tuple[float, float, str]]
    lines: list[tuple[float, float, float, float]]
    __slots__ = ("lines", "rects", "texts")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.rects = []
        self.texts = []
        self.lines = []
        return self

    def add_rect_filled(
        self, p_min: Any, p_max: Any, _col: int, _rounding: float = 0.0
    ) -> None:
        self.rects.append((p_min.x, p_min.y, p_max.x, p_max.y))

    def add_rect(self, _p_min: Any, _p_max: Any, _col: int) -> None:
        """Record a chip's outline: the pill's geometry."""
        self.rects.append((_p_min.x, _p_min.y, _p_max.x, _p_max.y))

    def add_line(self, p_min: Any, p_max: Any, _col: int, _thickness: float) -> None:
        self.lines.append((p_min.x, p_min.y, p_max.x, p_max.y))

    def add_text(self, pos: Any, _col: int, text: str) -> None:
        self.texts.append((pos.x, pos.y, text))


@final
class _Colors:
    """Theme slots, named by themselves — the bar only passes them through."""

    menu_bar_bg = "menu_bar_bg"
    separator = "separator"
    border = "border"
    header_hovered = "header_hovered"
    title_bg = "title_bg"
    text = "text"
    button = "button"
    button_hovered = "button_hovered"


@final
class _Buttons:
    left = "left"
    right = "right"


@final
class _Style:
    @staticmethod
    def color_(name: str) -> str:
        return name


@final
class _Viewport:
    pos = _Vec(0.0, 0.0)
    size = _Vec(_VIEWPORT_W, _VIEWPORT_H)


class _Enum:
    """Any ImGui flag or style name, each a distinct value of no effect here."""

    value = 0

    def __getattr__(self, _name: str) -> _Enum:
        return self


@final
class _FakeImGui:
    """The slice of ImGui the dock bar touches: a viewport, a mouse, a draw list."""

    Col_ = _Colors
    MouseButton_ = _Buttons

    draw: _DrawList
    _mouse: _Vec
    _clicked: bool
    _covered: bool
    _button: str
    _wheel: float
    _double: bool
    __slots__ = (
        "_button",
        "_clicked",
        "_covered",
        "_double",
        "_mouse",
        "_wheel",
        "draw",
    )

    def __new__(
        cls,
        *,
        mouse: _Vec | None = None,
        clicked: bool = False,
        covered: bool = False,
        button: str = "left",
        wheel: float = 0.0,
        double: bool = False,
    ) -> Self:
        self = super().__new__(cls)
        self._wheel = wheel
        self._double = double
        self.draw = _DrawList()
        self._mouse = mouse if mouse is not None else _Vec(-1.0, -1.0)
        self._clicked = clicked
        self._covered = covered
        self._button = button
        return self

    WindowFlags_ = _Enum()
    PopupFlags_ = _Enum()
    internal = SimpleNamespace(find_window_by_name={}.get)

    def is_popup_open(self, _name: str, _flags: int) -> bool:
        return False

    StyleVar_ = _Enum()

    def set_next_window_pos(self, _pos: object) -> None:
        pass

    def set_next_window_size(self, _size: object) -> None:
        pass

    def push_style_var(self, _var: int, _value: object) -> None:
        pass

    def pop_style_var(self, _count: int) -> None:
        pass

    def begin(self, _name: str, _open: None, _flags: int) -> None:
        pass

    def end(self) -> None:
        pass

    def is_window_hovered(self) -> bool:
        """Say whether no other window lies over the bar at the mouse."""
        return not self._covered

    ImVec4 = staticmethod(lambda *rgba: rgba)

    def get_main_viewport(self) -> type[_Viewport]:
        return _Viewport

    def get_window_draw_list(self) -> _DrawList:
        return self.draw

    def get_style(self) -> type[_Style]:
        return _Style

    def get_color_u32(self, name: str) -> int:
        return hash(name)

    def calc_text_size(self, text: str) -> _Vec:
        """Report a width proportional to the text, which is all layout needs."""
        return _Vec(len(text) * _CHAR_W, _TEXT_H)

    def get_mouse_pos(self) -> _Vec:
        return self._mouse

    def get_io(self) -> SimpleNamespace:
        return SimpleNamespace(mouse_wheel=self._wheel)

    def is_mouse_clicked(self, button: str) -> bool:
        return self._clicked and button == self._button

    def is_mouse_double_clicked(self, _button: str) -> bool:
        return self._double


@final
class _FakeScenes:
    """The two members of SceneReplica the dock bar uses."""

    frames: dict[str, Frame]
    focused: list[str]
    __slots__ = ("focused", "frames")

    def __new__(cls, frames: Mapping[str, Frame]) -> Self:
        self = super().__new__(cls)
        self.frames = dict(frames)
        self.focused = []
        return self

    def docked_frames(self) -> list[Frame]:
        return [f for f in self.frames.values() if f.is_docked]

    def raise_frame(self, frame_id: str) -> bool:
        frame = self.frames.get(frame_id)
        if frame is None:
            return False
        frame.restore()
        self.focused.append(frame_id)
        return True


def _frame(frame_id: str, title: str, *, visibility: FrameVisibility) -> Frame:
    return Frame(
        hub=HubId.stub(),
        frame_id=frame_id,
        title=title,
        owner_fds=set(),
        scenes={},
        scene_order=[],
        visibility=visibility,
        generation=FrameGeneration.never_shown(),
    )


@final
class _FakeRooms:
    """The Rooms the bar lists, and the actions clicks asked of them."""

    entries: tuple[RoomEntry, ...]
    asked: list[LayoutAction]
    reclaimed: int

    def __init__(self, count: int = 4, name: str = "") -> None:
        self.reclaimed = 0
        self.entries = tuple(
            RoomEntry(n, n == 1, False, name) for n in range(1, count + 1)
        )
        self.asked = []

    def room_entries(self) -> tuple[RoomEntry, ...]:
        return self.entries

    def apply(self, action: LayoutAction) -> None:
        self.asked.append(action)

    @property
    def editing(self) -> Self:
        return self

    @property
    def room(self) -> Self:
        return self

    @property
    def name_field(self) -> None:
        return None

    def settle_name(self) -> None:
        pass

    def reclaim_focus(self) -> None:
        self.reclaimed += 1

    def dock_order(self, docked: Sequence[Frame]) -> list[Frame]:
        return list(docked)


def _bar(scenes: _FakeScenes) -> DockBar:
    return DockBar(cast("SceneReplica", scenes))


_PILL_X = 140.0  # inside the first pill, right of four chips
_BAR_Y = _VIEWPORT_H - 15.0


def _chips(imgui: _FakeImGui) -> list[str]:
    return [text for _, _, text in imgui.draw.texts if text.isdigit()]


def _pills(imgui: _FakeImGui) -> list[str]:
    return [text for _, _, text in imgui.draw.texts if not text.isdigit()]


def test_the_bar_is_there_with_nothing_docked_and_has_no_rule() -> None:
    imgui = _FakeImGui()
    scenes = _FakeScenes(
        {"f1": _frame("f1", "Board", visibility=FrameVisibility.ON_SCREEN)}
    )
    _bar(scenes).render(imgui, AddressRendering(), _FakeRooms())

    assert _chips(imgui) == ["1", "2", "3", "4"]
    assert _pills(imgui) == []
    # The strip, the line along its top, and four chips.
    assert len(imgui.draw.rects) == 6


@pytest.mark.parametrize(
    ("button", "action"), [("left", SwitchRoom(2)), ("right", MoveToRoom(2))]
)
def test_a_click_on_a_chip_asks_for_its_room(button: str, action: LayoutAction) -> None:
    second = _Vec(10.0 + 24.0 + 10.0, _BAR_Y)
    rooms = _FakeRooms()
    imgui = _FakeImGui(mouse=second, clicked=True, button=button)
    _bar(_FakeScenes({})).render(imgui, AddressRendering(), rooms)

    assert rooms.asked == [action]


def test_a_double_click_on_a_chip_asks_to_name_the_room() -> None:
    rooms, bar = _FakeRooms(), _bar(_FakeScenes({}))
    chip = _Vec(20.0, _BAR_Y)
    bar.render(_FakeImGui(mouse=chip, clicked=True), AddressRendering(), rooms)
    second = _FakeImGui(mouse=chip, clicked=True, double=True)
    bar.render(second, AddressRendering(), rooms)

    assert rooms.asked == [SwitchRoom(1), NameRoom()]


def _labels(imgui: _FakeImGui) -> list[str]:
    return [text for _, _, text in imgui.draw.texts]


def test_a_named_room_shows_number_and_name() -> None:
    imgui = _FakeImGui()
    _bar(_FakeScenes({})).render(imgui, AddressRendering(), _FakeRooms(name="Deploys"))

    assert _labels(imgui) == [text for n in range(1, 5) for text in (str(n), "Deploys")]


def test_a_narrow_bar_keeps_only_the_current_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_Viewport, "size", _Vec(300.0, _VIEWPORT_H))
    imgui = _FakeImGui()
    _bar(_FakeScenes({})).render(imgui, AddressRendering(), _FakeRooms(name="Deploys"))

    assert _labels(imgui) == ["1", "Deploys", "2", "3", "4"]


def test_the_wheel_over_the_chips_asks_for_the_next_room() -> None:
    rooms = _FakeRooms()
    imgui = _FakeImGui(mouse=_Vec(20.0, _BAR_Y), wheel=-1.0)
    _bar(_FakeScenes({})).render(imgui, AddressRendering(), rooms)

    assert rooms.asked == [SwitchRoom(2)]


def test_parts_of_a_wheel_notch_add_up_from_one_frame_to_the_next() -> None:
    rooms = _FakeRooms()
    bar = _bar(_FakeScenes({}))
    half = _FakeImGui(mouse=_Vec(20.0, _BAR_Y), wheel=-0.5)

    bar.render(half, AddressRendering(), rooms)
    bar.render(half, AddressRendering(), rooms)

    assert rooms.asked == [SwitchRoom(2)]


def test_a_click_on_a_chip_under_another_window_does_nothing() -> None:
    rooms = _FakeRooms()
    imgui = _FakeImGui(mouse=_Vec(20.0, _BAR_Y), clicked=True, covered=True)
    _bar(_FakeScenes({})).render(imgui, AddressRendering(), rooms)

    assert rooms.asked == []


@pytest.mark.parametrize("width", [800.0, 420.0, 300.0])
def test_ten_chips_are_never_dropped_and_the_ellipsis_always_shows(
    width: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_Viewport, "size", _Vec(width, _VIEWPORT_H))
    docked = {
        f"f{i}": _frame(f"f{i}", f"Frame {i}", visibility=FrameVisibility.DOCKED)
        for i in range(12)
    }
    imgui = _FakeImGui()
    _bar(_FakeScenes(docked)).render(imgui, AddressRendering(), _FakeRooms(10))

    assert _chips(imgui) == [str(n) for n in range(1, 11)]
    assert _pills(imgui)[-1] == "..."
    for x, _, text in imgui.draw.texts:
        assert x + len(text) * _CHAR_W <= width


def test_the_bar_holds_the_docked_frames_and_leaves_the_on_screen_ones_out() -> None:
    """A mixed workspace paints one pill: the docked frame, not the ones up."""
    imgui = _FakeImGui()
    scenes = _FakeScenes(
        {
            "f1": _frame("f1", "Docked", visibility=FrameVisibility.DOCKED),
            "f2": _frame("f2", "Up", visibility=FrameVisibility.ON_SCREEN),
        }
    )
    _bar(scenes).render(imgui, AddressRendering(), _FakeRooms())

    assert _pills(imgui) == ["Docked"]


def test_a_pill_reads_the_title_the_seam_gives_not_the_raw_frame_title() -> None:
    """The dock shows the same label the window does (DES-089's one seam)."""
    imgui = _FakeImGui()
    scenes = _FakeScenes({"f1": _frame("f1", "Vox", visibility=FrameVisibility.DOCKED)})
    scenes.frames["f1"].heading.relabel("lux")
    bar = _bar(scenes)

    bar.render(imgui, AddressRendering(), _FakeRooms())

    assert _pills(imgui) == ["lux :: Vox"]


def test_the_bar_spans_the_viewport_along_its_bottom_edge() -> None:
    """The chrome sits flush to the bottom and runs the full width."""
    imgui = _FakeImGui()
    scenes = _FakeScenes(
        {"f1": _frame("f1", "Board", visibility=FrameVisibility.DOCKED)}
    )
    _bar(scenes).render(imgui, AddressRendering(), _FakeRooms())

    chrome = imgui.draw.rects[0]
    left, top, right, bottom = chrome
    assert left == 0.0
    assert right == _VIEWPORT_W
    assert bottom == _VIEWPORT_H
    assert bottom - top == DockBar.height()


def test_the_area_above_the_bar_is_the_work_area_less_its_height() -> None:
    viewport = SimpleNamespace(
        work_pos=SimpleNamespace(x=0.0, y=30.0),
        work_size=SimpleNamespace(x=800.0, y=570.0),
    )

    assert DockBar.area_above(viewport) == Rect(0.0, 30.0, 800.0, 570.0 - 30.0)


def test_each_pill_sits_inside_the_bar_and_pills_do_not_overlap() -> None:
    """Two pills lie side by side within the strip, in frame order."""
    imgui = _FakeImGui()
    scenes = _FakeScenes(
        {
            "f1": _frame("f1", "First", visibility=FrameVisibility.DOCKED),
            "f2": _frame("f2", "Second", visibility=FrameVisibility.DOCKED),
        }
    )
    _bar(scenes).render(imgui, AddressRendering(), _FakeRooms())

    bar_top = _VIEWPORT_H - DockBar.height()
    # The strip, its line, four chips and the rule come before the pills.
    first, second = imgui.draw.rects[7], imgui.draw.rects[8]
    assert first[2] <= second[0], "pills overlap"
    for pill in (first, second):
        assert pill[1] > bar_top, "pill escapes the top of the bar"
        assert pill[3] < _VIEWPORT_H, "pill escapes the bottom of the bar"
    assert _pills(imgui) == ["First", "Second"]


def test_clicking_a_pill_restores_its_frame_and_asks_for_focus() -> None:
    """The pill under the mouse is the frame that comes back."""
    on_pill = _Vec(_PILL_X, _BAR_Y)
    imgui = _FakeImGui(mouse=on_pill, clicked=True)
    frame = _frame("f1", "Board", visibility=FrameVisibility.DOCKED)
    scenes = _FakeScenes({"f1": frame})
    _bar(scenes).render(imgui, AddressRendering(), _FakeRooms())

    assert frame.is_on_screen
    assert scenes.focused == ["f1"]


def test_a_click_under_another_window_leaves_the_pill_alone() -> None:
    """A frame, panel or popup over the bar owns the click."""
    imgui = _FakeImGui(mouse=_Vec(_PILL_X, _BAR_Y), clicked=True, covered=True)
    frame = _frame("f1", "Board", visibility=FrameVisibility.DOCKED)
    scenes = _FakeScenes({"f1": frame})
    _bar(scenes).render(imgui, AddressRendering(), _FakeRooms())

    assert frame.is_docked
    assert scenes.focused == []


def test_pills_that_run_out_of_room_end_in_an_ellipsis() -> None:
    """The row stops at the viewport edge rather than painting off-screen."""
    imgui = _FakeImGui()
    wide = "W" * 40
    scenes = _FakeScenes(
        {
            f"f{i}": _frame(f"f{i}", f"{wide}{i}", visibility=FrameVisibility.DOCKED)
            for i in range(8)
        }
    )
    _bar(scenes).render(imgui, AddressRendering(), _FakeRooms())

    painted = _pills(imgui)
    assert painted[-1] == "..."
    assert len(painted) < 8, "every pill was painted despite running out of room"
    for x, _, _ in imgui.draw.texts:
        assert x < _VIEWPORT_W, "text painted past the right edge"


def test_the_line_above_the_dock_is_one_whole_pixel() -> None:
    imgui = _FakeImGui()
    scenes = _FakeScenes(
        {"f1": _frame("f1", "Board", visibility=FrameVisibility.DOCKED)}
    )
    _bar(scenes).render(imgui, AddressRendering(), _FakeRooms())

    top = _VIEWPORT_H - DockBar.height()

    assert (0.0, top, _VIEWPORT_W, top + 1.0) in imgui.draw.rects
    assert imgui.draw.lines == []


@pytest.mark.parametrize("button", ["left", "right"])
@pytest.mark.parametrize(
    "x",
    [32.0, 150.0, 700.0],
    ids=["gap between chips", "beside the hairline", "blank end"],
)
def test_a_click_on_an_empty_part_of_the_bar_hands_the_keys_back(
    x: float, button: str
) -> None:
    """The click focuses the bar's window; the selected frame must get it back."""
    rooms = _FakeRooms()
    imgui = _FakeImGui(mouse=_Vec(x, _BAR_Y), clicked=True, button=button)

    _bar(_FakeScenes({})).render(imgui, AddressRendering(), rooms)

    assert (rooms.reclaimed, rooms.asked) == (1, [])


def test_a_click_that_lands_on_another_window_is_not_the_bars() -> None:
    rooms = _FakeRooms()
    imgui = _FakeImGui(mouse=_Vec(700.0, _BAR_Y), clicked=True, covered=True)

    _bar(_FakeScenes({})).render(imgui, AddressRendering(), rooms)

    assert rooms.reclaimed == 0
