"""A floating frame sized to its content is sized again when the font changes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

import pytest
from imgui_bundle import imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.interface_face import FaceFiles, InterfaceFace
from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.theme.scale import Scale
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.interface_font import InterfaceFont

type _Wire = dict[str, object]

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


@final
class _Desk:
    """Untiled frames in the interface's own fonts, following its choices."""

    display: RealImguiPopups
    font: InterfaceFont

    def __new__(cls, display: RealImguiPopups) -> Self:
        self = super().__new__(cls)
        self.display = display
        self.font = display._server._settings.interface_font
        self.font.load()
        display._server._settings.restyle()
        display.untile()
        return self

    def paint(self, frames: int = 20) -> None:
        for _ in range(frames):
            self.font.follow()
            self.display.frames()

    def show(self, frame: str, *elements: _Wire) -> tuple[int, int]:
        self.display.show_wire(frame, *elements)
        self.paint()
        return self.size(frame)

    def size(self, frame: str) -> tuple[int, int]:
        window = self.display.frame_window(frame)
        return round(window.size.x), round(window.size.y)


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Desk]:
    for held in ("face", "code", "size"):
        monkeypatch.setattr(FontLoader, held, getattr(FontLoader, held))
    monkeypatch.setattr(TerminalFont, "font", None)
    wide = FontLoader.SYMBOLS  # DejaVu: wider than Inter on any machine
    family = FaceFiles.in_directory(wide.parent, *[wide.name] * 4)
    for families in ("_SYSTEM_MACOS", "_SYSTEM_LINUX"):
        monkeypatch.setattr(InterfaceFace, families, (family,))
    display = RealImguiPopups(monkeypatch)
    yield _Desk(display)
    Scale.follow(imgui.get_style())  # the size chosen here is held on the class
    display.destroy()


_CONTENTS = pytest.mark.parametrize(
    "elements",
    [(_TABLE,), (_TEXT,), (_TEXT, _TABLE, _FORM)],
    ids=["table", "text", "all"],
)


@_CONTENTS
@pytest.mark.parametrize("step", ["grow", "shrink"])
def test_a_new_size_gives_the_width_and_height_of_a_fresh_frame(
    desk: _Desk, elements: tuple[_Wire, ...], step: str
) -> None:
    before = desk.show("old", *elements)
    for _ in range(3):
        getattr(desk.font, step)()
        desk.paint(2)
    desk.paint()

    fresh = desk.show("new", *elements)

    width, height = desk.size("old")
    assert width == fresh[0]
    # A table that shrank keeps up to 2 px of slack under its last row.
    assert abs(height - fresh[1]) <= 2
    assert fresh != before


@_CONTENTS
def test_a_new_face_gives_the_size_of_a_fresh_frame(
    desk: _Desk, elements: tuple[_Wire, ...]
) -> None:
    desk.show("old", *elements)
    desk.font.choose_face("system")
    desk.paint()

    assert desk.size("old") == desk.show("new", *elements)


def test_a_frame_of_columns_widens_as_a_fresh_one_would(desk: _Desk) -> None:
    columns: _Wire = {
        "kind": "group",
        "id": "sides",
        "layout": "columns",
        "children": [_TEXT, _TABLE],
    }
    before = desk.show("old", columns)
    desk.font.grow()
    desk.font.grow()
    desk.paint()

    assert desk.size("old") == desk.show("new", columns)
    assert desk.size("old")[0] > before[0]


def test_there_and_back_leaves_the_frame_as_it_was(desk: _Desk) -> None:
    before = desk.show("old", _TEXT, _TABLE, _FORM)

    desk.font.grow()
    desk.paint()
    desk.font.reset()
    desk.paint()

    assert desk.size("old") == before


def test_the_frame_is_never_painted_smaller_on_the_way(desk: _Desk) -> None:
    width, height = desk.show("old", _TABLE)
    seen: list[tuple[int, int]] = []

    desk.font.grow()
    for _ in range(10):
        desk.paint(1)
        seen.append(desk.size("old"))

    assert min(w for w, _ in seen) >= width
    assert min(h for _, h in seen) >= height


def test_a_frame_sized_by_hand_keeps_its_size(desk: _Desk) -> None:
    desk.show("old", _TABLE)
    window = desk.display.frame_window("old")
    grip = (window.pos.x + window.size.x - 4, window.pos.y + window.size.y - 4)
    io = imgui.get_io()
    io.add_mouse_pos_event(*grip)
    desk.paint(2)
    io.add_mouse_button_event(0, True)
    desk.paint(2)
    io.add_mouse_pos_event(grip[0] + 60, grip[1] + 40)
    desk.paint(3)
    io.add_mouse_button_event(0, False)
    desk.paint(3)
    by_hand = desk.size("old")

    for _ in range(4):
        desk.font.grow()
    desk.paint()

    assert desk.size("old") == by_hand
