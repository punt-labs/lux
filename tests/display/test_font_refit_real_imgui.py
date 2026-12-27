"""After a font change a frame sized to its content is the size of a new one."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self, cast, final, get_args

import pytest
from imgui_bundle import imgui

from punt_lux.display.display_log import DisplayLog
from punt_lux.display.fonts import FontLoader
from punt_lux.display.interface_face import FaceFiles, InterfaceFace
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.theme.scale import Scale
from punt_lux.display.tiling.tile_action import MoveToRoom, SwitchRoom
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from punt_lux.display.interface_font import InterfaceFont

type _Wire = dict[str, object]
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


@pytest.fixture
def start(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[Callable[[], _Desk]]:
    """Start a Display over one saved layout, stopping the one before it."""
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
        width, height = desk.size("old")
        assert width == fresh[0], change
        # The menu bar grew over the old frame's top edge and moved it down while
        # its table was measured, which an auto-sized frame never measures again.
        assert abs(height - fresh[1]) <= (2 if auto_resize else 0), change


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
