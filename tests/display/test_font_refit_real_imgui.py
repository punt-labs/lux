"""After a font change a frame sized to its content is the size of a new one."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self, cast, final, get_args

import pytest
from imgui_bundle import imgui

from punt_lux.display.display_log import DisplayLog
from punt_lux.display.fonts import FontLoader
from punt_lux.display.interface_face import InterfaceFace
from punt_lux.display.point_size import PointSize
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.display.settings.setting import NumberSetting
from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.theme.scale import Scale
from punt_lux.display.tiling.tile_action import MoveToRoom, SwitchRoom
from punt_lux.display.title_bar_floor import TitleBarFloor
from punt_lux.display.typeface import FaceFiles
from tests.display.images.painted_picture import (
    FakeTextures,
    painted_quad,
    picture_file,
)
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from punt_lux.display.interface_font import InterfaceFont
    from punt_lux.display.replica import Frame

type _Wire = dict[str, object]
type _Kind = Literal[
    "small-picture", "large-picture", "table", "long-table", "markdown", "line"
]
type _FontChange = Literal["never", "first", "before-swap", "before-swap-back"]
type _Away = Literal["docked", "tiled", "other-room"]

_TABLE: _Wire = {
    "kind": "table",
    "id": "issues",
    "columns": ["Issue", "Title", "State", "Owner"],
    "rows": [
        [f"PL-{i}", "Rename a terminal where its name is shown", "In Progress", "dna"]
        for i in range(8)
    ],
}
_TEXT: _Wire = {
    "kind": "text",
    "id": "status",
    "content": "Coverage and gate status for the Display package",
}
_FORM: _Wire = {"kind": "input_text", "id": "name", "label": "Name of the terminal"}
_LONG_TABLE: _Wire = {**_TABLE, "rows": cast("list[object]", _TABLE["rows"]) * 12}
_MARKDOWN: _Wire = {
    "kind": "markdown",
    "id": "notes",
    "content": "# Release notes\n\n"
    + "The gate ran on both machines and each unit passed. " * 12
    + "\n\n- one item\n- another item\n",
}
_LOG: _Wire = {
    "kind": "log",
    "id": "build",
    "lines": [f"12:00:{i:02d} built module {i}" for i in range(50)],
}
_COLUMNS: _Wire = {
    "kind": "group",
    "id": "sides",
    "layout": "columns",
    "children": [_TEXT, _TABLE],
}

# Every kind of content whose width or height answers to the frame's own.
_CONTENTS = pytest.mark.parametrize(
    "elements",
    [
        (_TEXT,),
        (_TABLE,),
        (_TEXT, _TABLE, _FORM),
        (_MARKDOWN,),
        (_LOG,),
        (_LONG_TABLE,),
        (_COLUMNS,),
    ],
    ids=["text", "table", "all", "markdown", "log", "long-table", "columns"],
)


@final
class _Desk:
    """Untiled frames in the interface's own fonts, following its choices."""

    display: RealImguiPopups
    font: InterfaceFont
    _opened: int

    def __new__(cls, display: RealImguiPopups, points: float) -> Self:
        self = super().__new__(cls)
        self.display = display
        self._opened = 0
        self.font = display._server._settings.interface_font
        self.font._size.choose(points)
        self.font.load()
        display._server._settings.restyle()
        if display.layout.is_tiling:
            display.untile()
        return self

    def paint(self, frames: int = 20) -> None:
        for _ in range(frames):
            self.font.follow()
            self.display.frames()

    def show(
        self, frame: str, *elements: _Wire, auto_resize: bool = False
    ) -> tuple[int, int]:
        flags = {"auto_resize": True} if auto_resize else None
        self.display.show_wire(frame, *elements, title="Report", flags=flags)
        self.paint()
        return self.size(frame)

    def size(self, frame: str) -> tuple[int, int]:
        window = self.display.frame_window(frame)
        return round(window.size.x), round(window.size.y)

    def take(self, change: str | float) -> None:
        """Choose a face by name or a size in points, one step at a time."""
        if isinstance(change, str):
            self.font.choose_face("inter" if change == "inter" else "system")
        else:
            while self.font.points != change:
                step = self.font.grow if self.font.points < change else self.font.shrink
                step()
                self.paint(2)
        self.paint()

    def fresh_size(
        self, *elements: _Wire, auto_resize: bool = False
    ) -> tuple[int, int]:
        """Return the size a frame that opens now takes, and close it.

        Each has an ID of its own, since ImGui keeps the window of a closed frame.
        """
        self._opened += 1
        frame = f"fresh-{self._opened}"
        size = self.show(frame, *elements, auto_resize=auto_resize)
        self.display.dispose_frame(frame)
        self.paint(3)
        return size

    def drag_corner(self, frame: str) -> tuple[int, int]:
        """Pull ``frame``'s corner out by hand; return its new size."""
        window = self.display.frame_window(frame)
        grip = (window.pos.x + window.size.x - 4, window.pos.y + window.size.y - 4)
        io = imgui.get_io()
        io.add_mouse_pos_event(*grip)
        self.paint(2)
        io.add_mouse_button_event(0, True)
        self.paint(2)
        io.add_mouse_pos_event(grip[0] + 60, grip[1] + 40)
        self.paint(3)
        io.add_mouse_button_event(0, False)
        self.paint(3)
        return self.size(frame)

    def place(self, frame: str) -> tuple[float, float]:
        window = self.display.frame_window(frame)
        return window.pos.x, window.pos.y

    def drag_title(self, frame: str, to: tuple[float, float]) -> tuple[float, float]:
        """Drag ``frame`` by its title bar until it is at ``to``; return its place."""
        x, y = self.place(frame)
        grip = (x + 60.0, y + 8.0)
        io = imgui.get_io()
        io.add_mouse_pos_event(*grip)
        self.paint(2)
        io.add_mouse_button_event(0, True)
        self.paint(2)
        io.add_mouse_pos_event(to[0] + 60.0, to[1] + 8.0)
        self.paint(3)
        io.add_mouse_button_event(0, False)
        self.paint(3)
        return self.place(frame)

    def nearest_inside(
        self, frame: str, to: tuple[float, float]
    ) -> tuple[float, float]:
        """Return the place nearest ``to`` where ``frame`` is wholly on screen."""
        area = self.display.layout._dock.area_above(imgui.get_main_viewport())
        size = self.display.frame_window(frame).size
        return (
            max(area.x, min(to[0], area.x + area.width - size.x)),
            max(area.y, min(to[1], area.y + area.height - size.y)),
        )

    def click(self, x: float, y: float) -> None:
        io = imgui.get_io()
        io.add_mouse_pos_event(x, y)
        self.paint(3)
        io.add_mouse_button_event(0, True)
        self.paint(2)
        io.add_mouse_button_event(0, False)
        self.paint(3)

    @staticmethod
    def bar_height() -> float:
        return imgui.get_main_viewport().work_pos.y

    def put_away(self, frame: str, where: _Away) -> None:
        """Take ``frame`` off the screen, or into a tile."""
        if where == "docked":
            self.display._server._scenes.minimize(frame)
        elif where == "tiled":
            self.display.untile()  # flips tiling, so this tiles
        else:
            self.display.layout.apply(MoveToRoom(2))
        self.paint()

    def bring_back(self, frame: str, where: _Away) -> None:
        """Undo :meth:`put_away`."""
        if where == "docked":
            key = self.display.key(frame)
            self.display.layout.raise_frame(frame, key.hub)
        elif where == "tiled":
            self.display.untile()
        else:
            self.display.layout.apply(SwitchRoom(2))
        self.paint()


@pytest.fixture(params=[72.0, 96.0], ids=["mac-inch", "linux-inch"])
def pixels_per_inch(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> float:
    """Draw at the inch and the default sizes of each platform, on either one.

    Both are needed: Lux scales a frame's bars and padding by how far the text
    is from the platform's default size.
    """
    inch = cast("float", request.param)
    default = PointSize.INTERFACE.points_on("Darwin" if inch == 72.0 else "Linux")
    size = NumberSetting("interface_size", default, 7.0, 24.0)

    def per_point(_system: str) -> float:
        return inch / 72.0

    monkeypatch.setattr(PointSize, "_per_point", staticmethod(per_point))
    monkeypatch.setattr("punt_lux.display.interface_font.INTERFACE_SIZE", size)
    return inch


@pytest.fixture
def start(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, pixels_per_inch: float
) -> Iterator[Callable[[], _Desk]]:
    """Start a Display over one saved layout, stopping the one before it."""
    assert PointSize.to_pixels(72.0) == pixels_per_inch
    for held in ("face", "code", "size"):
        monkeypatch.setattr(FontLoader, held, getattr(FontLoader, held))
    monkeypatch.setattr(TerminalFont, "font", None)
    wide = FontLoader.SYMBOLS  # DejaVu: wider than Inter on any machine
    family = FaceFiles.in_directory(wide.parent, *[wide.name] * 4)
    for families in ("_SYSTEM_MACOS", "_SYSTEM_LINUX"):
        monkeypatch.setattr(InterfaceFace, families, (family,))
    running: list[_Desk] = []

    def stop() -> None:
        for desk in running:
            desk.display.layout.save()
            Scale.follow(imgui.get_style())  # the size chosen is held on the class
            desk.display.destroy()
        running.clear()

    def start_desk() -> _Desk:
        points = running[0].font.points if running else 13.0
        stop()
        display = RealImguiPopups(monkeypatch)
        display.layout.keep(
            DisplayLog().record_error, RoomsFile(tmp_path / "rooms.json")
        )
        running.append(_Desk(display, points))
        return running[0]

    yield start_desk
    stop()


@pytest.fixture
def desk(start: Callable[[], _Desk]) -> _Desk:
    return start()


@pytest.fixture
def textures(monkeypatch: pytest.MonkeyPatch) -> FakeTextures:
    return FakeTextures(monkeypatch)


def _picture(folder: Path, width: int, height: int) -> _Wire:
    return {"kind": "image", "id": "p", "path": picture_file(folder, width, height)}


@_CONTENTS
@pytest.mark.parametrize("auto_resize", [False, True], ids=["fitted", "auto"])
@pytest.mark.parametrize(
    "changes",
    [(18.0, 13.0), (9.0, 13.0, 16.0), ("system", 15.0, "inter", 13.0, "system")],
    ids=["up-and-back", "down-and-up", "faces"],
)
def test_a_frame_is_the_size_of_a_fresh_one_after_every_change(
    desk: _Desk,
    elements: tuple[_Wire, ...],
    changes: tuple[str | float, ...],
    auto_resize: bool,
) -> None:
    desk.show("old", *elements, auto_resize=auto_resize)

    for change in changes:
        desk.take(change)
        fresh = desk.fresh_size(*elements, auto_resize=auto_resize)
        assert desk.size("old") == fresh, change


@pytest.mark.parametrize("kind", ["picture", "long-table"])
def test_a_size_reset_from_the_open_menu_fits_the_screen_once_it_closes(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, kind: str
) -> None:
    content = _picture(tmp_path, 1200, 1200) if kind == "picture" else _LONG_TABLE
    desk.show("old", content)
    desk.take(24.0)
    tall_bar = desk.bar_height()

    desk.click(tall_bar, tall_bar / 2)  # the first menu
    desk.take(13.0)
    assert desk.bar_height() == tall_bar  # an open menu holds the bar's size
    desk.click(990.0, 700.0)

    assert desk.bar_height() < tall_bar
    assert desk.size("old") == desk.fresh_size(content)


def test_a_font_change_leaves_the_frame_where_it_is(desk: _Desk) -> None:
    desk.show("old", _TABLE)
    window = desk.display.frame_window("old")
    imgui.internal.set_window_pos(window, (210.0, 170.0))
    desk.paint(3)

    desk.take(16.0)

    place = desk.display.frame_window("old").pos
    assert (place.x, place.y) == (210.0, 170.0)


def test_the_frame_is_never_seen_at_a_size_on_the_way(desk: _Desk) -> None:
    before = desk.show("old", _TABLE)
    seen: set[tuple[int, int]] = set()

    desk.font.grow()
    for _ in range(20):
        desk.paint(1)
        if not desk.display.frame_window("old").hidden:
            seen.add(desk.size("old"))

    assert seen <= {before, desk.fresh_size(_TABLE)}


@pytest.mark.parametrize("kind", ["picture", "table"])
def test_a_frame_keeps_up_with_a_font_that_changes_on_every_pass(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, kind: str
) -> None:
    content = _TABLE if kind == "table" else _picture(tmp_path, 160, 120)
    desk.show("old", content)

    for _ in range(5):
        desk.font.grow()
        desk.paint(1)
    desk.paint()

    assert desk.size("old") == desk.fresh_size(content)


def test_a_frame_sized_by_hand_keeps_its_size(desk: _Desk) -> None:
    desk.show("old", _TABLE)
    by_hand = desk.drag_corner("old")

    for _ in range(4):
        desk.font.grow()
    desk.paint()

    assert desk.size("old") == by_hand


def test_a_frame_with_a_declared_size_keeps_it(desk: _Desk) -> None:
    desk.display.show_wire("old", _TABLE, size=(420, 260))
    desk.paint()

    desk.take(16.0)

    assert desk.size("old") == (420, 260)


@pytest.mark.parametrize("away", get_args(_Away.__value__))
def test_a_frame_out_of_sight_during_the_change_returns_at_the_new_size(
    desk: _Desk, away: _Away
) -> None:
    desk.show("old", _MARKDOWN)
    desk.put_away("old", away)

    desk.take(16.0)
    desk.bring_back("old", away)

    assert desk.size("old") == desk.fresh_size(_MARKDOWN)


@pytest.mark.parametrize("away", get_args(_Away.__value__))
def test_a_frame_sized_by_hand_returns_at_its_own_size(
    desk: _Desk, away: _Away
) -> None:
    desk.show("old", _TABLE)
    by_hand = desk.drag_corner("old")
    desk.put_away("old", away)

    desk.take(16.0)
    desk.bring_back("old", away)

    assert desk.size("old") == by_hand


@_CONTENTS
def test_a_restart_after_a_change_returns_the_frame_at_that_size(
    start: Callable[[], _Desk], elements: tuple[_Wire, ...]
) -> None:
    desk = start()
    desk.show("old", *elements)
    desk.take(16.0)

    again = start()

    assert again.font.points == 16.0
    assert again.show("old", *elements) == again.fresh_size(*elements)


@pytest.mark.parametrize("away", get_args(_Away.__value__))
def test_a_change_while_out_of_sight_is_caught_up_with_after_a_restart(
    start: Callable[[], _Desk], away: _Away
) -> None:
    desk = start()
    desk.show("old", _MARKDOWN)
    desk.put_away("old", away)
    desk.take(16.0)

    again = start()
    again.display.show_wire("old", _MARKDOWN, title="Report")
    again.paint()
    if away != "tiled":  # a Display here starts with its frames afloat
        again.bring_back("old", away)

    assert again.size("old") == again.fresh_size(_MARKDOWN)


def test_a_frame_sized_by_hand_keeps_its_size_through_a_restart(
    start: Callable[[], _Desk],
) -> None:
    desk = start()
    desk.show("old", _TABLE)
    by_hand = desk.drag_corner("old")
    desk.take(16.0)

    assert start().show("old", _TABLE) == by_hand


_PICTURES = pytest.mark.parametrize(
    "size", [(160, 120), (1600, 1000), (300, 1200)], ids=["small", "large", "tall"]
)


@_PICTURES
@pytest.mark.parametrize("auto_resize", [False, True], ids=["opened", "auto"])
def test_a_picture_frame_is_the_size_of_a_fresh_one_after_every_change(
    desk: _Desk,
    textures: FakeTextures,
    tmp_path: Path,
    size: tuple[int, int],
    auto_resize: bool,
) -> None:
    picture = _picture(tmp_path, *size)
    desk.show("old", picture, auto_resize=auto_resize)

    for points in (17.0, 24.0, 13.0):
        desk.take(points)
        fresh = desk.fresh_size(picture, auto_resize=auto_resize)
        assert desk.size("old") == fresh, points


@_PICTURES
def test_the_whole_picture_stays_inside_its_frame_after_every_change(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, size: tuple[int, int]
) -> None:
    desk.show("old", _picture(tmp_path, *size))

    for points in (17.0, 24.0, 13.0):
        desk.take(points)
        window = desk.display.frame_window("old")
        shown = painted_quad(textures.uploaded[-1])
        assert shown.x > window.pos.x, points
        assert shown.x + shown.width < window.pos.x + window.size.x, points
        assert shown.y + shown.height < window.pos.y + window.size.y, points


def test_a_picture_frame_is_never_seen_at_a_size_on_the_way(
    desk: _Desk, textures: FakeTextures, tmp_path: Path
) -> None:
    picture = _picture(tmp_path, 160, 120)
    before = desk.show("old", picture)
    seen: set[tuple[int, int]] = set()

    desk.font.grow()
    for _ in range(20):
        desk.paint(1)
        if not desk.display.frame_window("old").hidden:
            seen.add(desk.size("old"))

    assert seen <= {before, desk.fresh_size(picture)}


def test_a_zoomed_picture_keeps_its_zoom_while_its_frame_takes_the_new_size(
    desk: _Desk, textures: FakeTextures, tmp_path: Path
) -> None:
    picture = _picture(tmp_path, 1600, 1000)
    desk.show("old", picture)
    fitted = painted_quad(textures.uploaded[-1])
    io = imgui.get_io()
    io.add_mouse_pos_event(fitted.x + fitted.width / 2, fitted.y + fitted.height / 2)
    desk.paint(3)
    io.add_mouse_wheel_event(0.0, 4.0)
    desk.paint(3)
    zoomed = painted_quad(textures.uploaded[-1]).width
    assert zoomed > fitted.width

    for points in (24.0, 13.0):
        desk.take(points)
        assert painted_quad(textures.uploaded[-1]).width == pytest.approx(zoomed)
        assert desk.size("old") == desk.fresh_size(picture)


def test_a_picture_frame_sized_by_hand_keeps_its_size(
    desk: _Desk, textures: FakeTextures, tmp_path: Path
) -> None:
    desk.show("old", _picture(tmp_path, 160, 120))
    by_hand = desk.drag_corner("old")

    desk.take(17.0)

    assert desk.size("old") == by_hand


@pytest.mark.parametrize("away", get_args(_Away.__value__))
def test_a_picture_frame_out_of_sight_returns_at_the_new_size_or_the_users(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, away: _Away
) -> None:
    picture = _picture(tmp_path, 160, 120)
    desk.show("old", picture)
    desk.put_away("old", away)
    desk.take(17.0)
    desk.bring_back("old", away)
    assert desk.size("old") == desk.fresh_size(picture)

    by_hand = desk.drag_corner("old")
    desk.put_away("old", away)
    desk.take(13.0)
    desk.bring_back("old", away)

    assert desk.size("old") == by_hand


@pytest.mark.parametrize("by_hand", [False, True], ids=["opened", "by-hand"])
def test_a_picture_frame_keeps_whose_size_it_has_through_a_restart(
    start: Callable[[], _Desk],
    textures: FakeTextures,
    tmp_path: Path,
    by_hand: bool,
) -> None:
    picture = _picture(tmp_path, 160, 120)
    desk = start()
    desk.show("old", picture)
    if by_hand:
        desk.drag_corner("old")
    before = desk.size("old")

    again = start()
    assert again.show("old", picture) == before
    again.take(17.0)

    expected = before if by_hand else again.fresh_size(picture)
    assert again.size("old") == expected


def _content(kind: _Kind, folder: Path) -> _Wire:
    match kind:
        case "small-picture":
            return _picture(folder, 160, 120)
        case "large-picture":
            return _picture(folder, 1600, 1000)
        case "table":
            return _TABLE
        case "long-table":
            return _LONG_TABLE
        case "markdown":
            return _MARKDOWN
        case "line":
            return _TEXT


_KINDS = get_args(_Kind.__value__)
_SWAPS = pytest.mark.parametrize(
    ("first", "second"), [(a, b) for a in _KINDS for b in _KINDS if a != b]
)
_ONE_INCH = pytest.mark.parametrize(
    "pixels_per_inch", [72.0], ids=["mac-inch"], indirect=True
)


def _is_picture(kind: _Kind) -> bool:
    return kind.endswith("picture")


@_ONE_INCH
@_SWAPS
@pytest.mark.parametrize("font_change", get_args(_FontChange.__value__))
def test_a_frame_that_swaps_a_picture_for_content_is_the_size_of_a_fresh_one(
    desk: _Desk,
    textures: FakeTextures,
    tmp_path: Path,
    first: _Kind,
    second: _Kind,
    font_change: _FontChange,
) -> None:
    """Swap the content of one frame, and swap it back.

    Between two pictures, or two contents that are not pictures, the frame keeps
    its width: only a font change, or a change of what sizes it, gives it another.
    """
    one, two = _content(first, tmp_path), _content(second, tmp_path)
    if font_change == "first":
        desk.take(17.0)
    desk.show("old", one)
    for content, moment in ((two, "before-swap"), (one, "before-swap-back")):
        if font_change == moment:
            desk.take(17.0)
        before = desk.size("old")
        after = desk.show("old", content)
        if _is_picture(first) != _is_picture(second):
            assert after == desk.fresh_size(content), moment
        elif _is_picture(first):
            assert after == before, moment
        else:
            bar = imgui.get_style().scrollbar_size
            assert abs(after[0] - before[0]) <= bar, moment


@_ONE_INCH
@_SWAPS
def test_a_frame_sized_by_hand_keeps_its_size_whatever_it_shows(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, first: _Kind, second: _Kind
) -> None:
    one, two = _content(first, tmp_path), _content(second, tmp_path)
    desk.show("old", one)
    desk.show("old", two)
    by_hand = desk.drag_corner("old")

    assert desk.show("old", one) == by_hand
    desk.take(17.0)
    assert desk.show("old", two) == by_hand


@_ONE_INCH
@pytest.mark.parametrize("picture", ["small-picture", "large-picture"])
@pytest.mark.parametrize("other", ["table", "long-table", "markdown", "line"])
def test_a_picture_frame_that_gains_a_tab_of_content_fits_as_a_fresh_one(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, picture: _Kind, other: _Kind
) -> None:
    shown, added = _content(picture, tmp_path), _content(other, tmp_path)
    desk.show("old", shown)
    desk.display.show_tab("old", "more", added)
    desk.paint()

    desk.display.show_wire("fresh", shown, title="Report")
    desk.display.show_tab("fresh", "more", added)
    desk.paint()

    assert desk.size("old") == desk.size("fresh")


@_ONE_INCH
@pytest.mark.parametrize("first", ["small-picture", "table"])
@pytest.mark.parametrize("away", get_args(_Away.__value__))
def test_a_frame_that_swaps_out_of_sight_returns_at_the_size_of_a_fresh_one(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, first: _Kind, away: _Away
) -> None:
    second: _Kind = "table" if first == "small-picture" else "small-picture"
    content = _content(second, tmp_path)
    desk.show("old", _content(first, tmp_path))
    desk.put_away("old", away)
    desk.show("old", content)
    desk.bring_back("old", away)

    assert desk.size("old") == desk.fresh_size(content)


@_ONE_INCH
def test_a_frame_that_swaps_is_never_seen_at_a_size_on_the_way(
    desk: _Desk, textures: FakeTextures, tmp_path: Path
) -> None:
    before = desk.show("old", _picture(tmp_path, 160, 120))
    seen: set[tuple[int, int]] = set()

    desk.display.show_wire("old", _TABLE, title="Report")
    for _ in range(20):
        desk.paint(1)
        if not desk.display.frame_window("old").hidden:
            seen.add(desk.size("old"))

    assert seen <= {before, desk.fresh_size(_TABLE)}


@_ONE_INCH
def test_a_width_set_by_hand_still_shrinks_to_a_narrower_screen(
    desk: _Desk, textures: FakeTextures, tmp_path: Path
) -> None:
    desk.show("old", _picture(tmp_path, 1600, 1000))
    wide = desk.drag_corner("old")[0]
    desk.show("old", _TABLE)

    imgui.get_io().display_size = imgui.ImVec2(700, 800)
    desk.paint()

    assert wide > 700
    assert desk.size("old")[0] <= 700


@_ONE_INCH
@pytest.mark.parametrize("points", [13.0, 17.0, 20.0, 24.0])
@pytest.mark.parametrize("owner", ["lux", "quarry", "fonts-menu"])
def test_a_frame_as_wide_as_its_title_shows_all_of_it_on_a_dense_screen(
    desk: _Desk, monkeypatch: pytest.MonkeyPatch, points: float, owner: str
) -> None:
    """A half-pixel advance makes the parts of a title measure wider than the whole."""
    imgui.get_io().display_framebuffer_scale = imgui.ImVec2(2.0, 2.0)
    desk.take(points)
    title = f"{owner} :: Test results"
    drawn: list[str] = []
    fitted_label = TitleBarFloor.fitted_label

    def spy(floor: TitleBarFloor, frame: Frame, label: str, *, dotted: bool) -> str:
        drawn.append(fitted_label(floor, frame, label, dotted=dotted))
        return drawn[-1]

    monkeypatch.setattr(TitleBarFloor, "fitted_label", spy)

    line: _Wire = {"kind": "text", "id": "t", "content": "x"}
    desk.display.show_wire("old", line, title=title)
    desk.paint()

    assert drawn[-1].startswith(title)


@_ONE_INCH
@pytest.mark.parametrize("passes", [1, 20], ids=["at-once", "later"])
@pytest.mark.parametrize("kind", ["small-picture", "table"])
def test_a_frame_that_never_floated_follows_a_font_change_once_freed(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, kind: _Kind, passes: int
) -> None:
    """Change the face, not the size: the menu bar keeps its height, so no later
    change of the room for frames refits this one."""
    content = _content(kind, tmp_path)
    desk.display.untile()  # flips tiling, so this tiles
    desk.show("old", content)
    desk.display.untile()
    desk.paint(passes)

    desk.font.choose_face("system")
    desk.paint()

    assert desk.size("old") == desk.fresh_size(content)


_CORNERS = pytest.mark.parametrize(
    "corner", [(660.0, 530.0), (12.0, 530.0), (790.0, 40.0)], ids=["low", "left", "top"]
)


@_ONE_INCH
@_CORNERS
@pytest.mark.parametrize("second", ["table", "long-table", "markdown", "line"])
def test_a_moved_picture_frame_stays_on_screen_when_it_swaps(
    desk: _Desk,
    textures: FakeTextures,
    tmp_path: Path,
    corner: tuple[float, float],
    second: _Kind,
) -> None:
    desk.show("old", _picture(tmp_path, 160, 120))
    moved = desk.drag_title("old", corner)
    assert moved == desk.nearest_inside("old", corner)

    desk.show("old", _content(second, tmp_path))

    assert desk.size("old") == desk.fresh_size(_content(second, tmp_path))
    assert desk.place("old") == desk.nearest_inside("old", moved)


@_ONE_INCH
def test_a_moved_content_frame_stays_on_screen_when_it_swaps_for_a_picture(
    desk: _Desk, textures: FakeTextures, tmp_path: Path
) -> None:
    desk.show("old", _TEXT)
    width, height = desk.size("old")
    moved = desk.drag_title("old", (990.0 - width, 740.0 - height))

    desk.show("old", _picture(tmp_path, 1600, 1000))

    assert desk.place("old") == desk.nearest_inside("old", moved)


@_ONE_INCH
@pytest.mark.parametrize("restarts", [False, True], ids=["running", "restarted"])
@pytest.mark.parametrize(
    ("first", "second", "to"),
    [("line", "large-picture", (844.0, 440.0)), ("small-picture", "table", (730, 490))],
)
def test_a_moved_frame_stays_on_screen_when_it_swaps_even_after_a_restart(
    start: Callable[[], _Desk],
    textures: FakeTextures,
    tmp_path: Path,
    first: _Kind,
    second: _Kind,
    to: tuple[float, float],
    restarts: bool,
) -> None:
    desk = start()
    desk.show("old", _content(first, tmp_path))
    assert desk.drag_title("old", to) == to == desk.nearest_inside("old", to)
    if restarts:
        desk = start()
        desk.show("old", _content(first, tmp_path))
        assert desk.place("old") == to

    desk.show("old", _content(second, tmp_path))

    assert desk.place("old") == desk.nearest_inside("old", to) != to


@_ONE_INCH
@pytest.mark.parametrize("cause", ["swap", "font"])
def test_a_moved_frame_that_still_fits_does_not_move(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, cause: str
) -> None:
    desk.show("old", _picture(tmp_path, 160, 120))
    before = desk.size("old")
    moved = desk.drag_title("old", (300.0, 300.0))

    if cause == "swap":
        desk.show("old", _TABLE)
    else:
        desk.take(17.0)

    assert desk.size("old") != before
    assert desk.place("old") == moved == (300.0, 300.0)


@_ONE_INCH
@pytest.mark.parametrize("auto_resize", [False, True], ids=["fitted", "auto"])
@pytest.mark.parametrize("kind", ["small-picture", "table", "markdown", "line"])
@pytest.mark.parametrize("change", [17.0, 24.0, "system"])
def test_a_moved_frame_stays_on_screen_when_the_font_enlarges_it(
    desk: _Desk,
    textures: FakeTextures,
    tmp_path: Path,
    kind: _Kind,
    change: str | float,
    auto_resize: bool,
) -> None:
    desk.show("old", _content(kind, tmp_path), auto_resize=auto_resize)
    width, height = desk.size("old")
    moved = desk.drag_title("old", (995.0 - width, 760.0 - height))
    assert moved == desk.nearest_inside("old", moved)

    desk.take(change)

    assert desk.place("old") == desk.nearest_inside("old", moved)


@_ONE_INCH
def test_a_moved_frame_under_the_menu_bar_clears_the_taller_bar(desk: _Desk) -> None:
    desk.show("old", _TABLE)
    under_bar = (200.0, desk.bar_height() + 12.0)
    moved = desk.drag_title("old", under_bar)
    assert moved == under_bar

    desk.take(24.0)

    assert moved[1] < desk.bar_height()
    assert desk.place("old") == desk.nearest_inside("old", moved)


@_ONE_INCH
def test_a_taller_menu_bar_covers_no_more_of_a_frame_put_under_it(desk: _Desk) -> None:
    desk.show("old", _TEXT)
    bar = desk.bar_height()
    assert desk.drag_title("old", (200.0, bar - 10.0)) == (200.0, bar - 10.0)

    desk.take(20.0)

    assert desk.place("old") == (200.0, desk.bar_height() - 10.0)


@_ONE_INCH
@pytest.mark.parametrize("cause", ["swap", "font"])
def test_a_frame_put_partly_off_the_screen_is_not_pulled_back(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, cause: str
) -> None:
    desk.show("old", _picture(tmp_path, 160, 120))
    moved = desk.drag_title("old", (900.0, 552.0))
    assert moved != desk.nearest_inside("old", moved)

    if cause == "swap":
        desk.show("old", _TABLE)
    else:
        desk.take(17.0)

    assert desk.place("old") == moved


@_ONE_INCH
def test_a_frame_hung_over_one_edge_is_still_kept_inside_the_others(
    desk: _Desk, textures: FakeTextures, tmp_path: Path
) -> None:
    """A few pixels under the Room bar do not let its close button leave the screen."""
    desk.show("old", _picture(tmp_path, 160, 120))
    moved = desk.drag_title("old", (660.0, 552.0))
    assert desk.nearest_inside("old", moved)[1] < moved[1]

    desk.show("old", _TABLE)

    assert desk.place("old") == (desk.nearest_inside("old", moved)[0], moved[1])


@_ONE_INCH
def test_a_moved_frame_kept_on_screen_is_still_the_users(
    desk: _Desk, textures: FakeTextures, tmp_path: Path
) -> None:
    """Content that arrives later grows it where it is, as it does any moved frame."""
    desk.show("old", _picture(tmp_path, 160, 120))
    desk.drag_title("old", (660.0, 530.0))
    desk.show("old", _TEXT)
    desk.drag_title("old", (600.0, 600.0))
    desk.take(14.0)
    kept, short = desk.place("old"), desk.size("old")

    desk.show("old", _TEXT, _TABLE)

    assert desk.size("old")[1] > short[1]
    assert desk.place("old") == kept


@_ONE_INCH
def test_a_frame_dragged_again_after_a_swap_goes_where_it_is_put(
    desk: _Desk, textures: FakeTextures, tmp_path: Path
) -> None:
    desk.show("old", _picture(tmp_path, 160, 120))
    desk.drag_title("old", (660.0, 530.0))
    desk.show("old", _TABLE)

    moved = desk.drag_title("old", (700.0, 600.0))
    desk.paint()

    assert desk.place("old") == moved == (700.0, 600.0)


@_ONE_INCH
@pytest.mark.parametrize("cause", ["swap", "font"])
def test_a_picture_moved_among_tiles_stays_on_screen(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, cause: str
) -> None:
    """A picture floats over the tiles, where Lux never held its place."""
    picture = _picture(tmp_path, 160, 120)
    floating = {"floating": True}
    desk.display.untile()  # flips tiling, so this tiles
    desk.display.show_wire("old", picture, title="Report", flags=floating)
    desk.paint()
    width, height = desk.size("old")
    moved = desk.drag_title("old", (995.0 - width, 760.0 - height))
    assert moved == desk.nearest_inside("old", moved)

    if cause == "swap":
        desk.display.show_wire("old", _TABLE, title="Report", flags=floating)
        desk.paint()
    else:
        desk.take(24.0)

    assert desk.size("old") != (width, height)
    assert desk.place("old") == desk.nearest_inside("old", moved)


@_ONE_INCH
@pytest.mark.parametrize("away", get_args(_Away.__value__))
def test_a_moved_frame_that_swaps_out_of_sight_returns_on_screen(
    desk: _Desk, textures: FakeTextures, tmp_path: Path, away: _Away
) -> None:
    desk.show("old", _picture(tmp_path, 160, 120))
    moved = desk.drag_title("old", (660.0, 530.0))
    desk.put_away("old", away)
    desk.show("old", _TABLE)
    desk.bring_back("old", away)

    assert desk.place("old") == desk.nearest_inside("old", moved)
