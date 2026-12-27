"""TileBorder pushes the theme's border for a tile and pops it after."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest

from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.tile_border import TileBorder


class _Imgui:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []
        self.Col_ = SimpleNamespace(
            border=SimpleNamespace(value=5), window_bg=SimpleNamespace(value=6)
        )
        self.StyleVar_ = SimpleNamespace(
            window_border_size=SimpleNamespace(value=1),
            window_padding=SimpleNamespace(value=2),
            frame_padding=SimpleNamespace(value=3),
            item_spacing=SimpleNamespace(value=4),
        )

    def push_style_color(self, which: int, colour: object) -> None:
        self.calls.append(("colour", (which, colour)))

    def push_style_var(self, which: int, value: float) -> None:
        self.calls.append(("var", (which, value)))

    def pop_style_var(self, count: int = 1) -> None:
        self.calls.append(("pop_var", count))

    def pop_style_color(self, count: int = 1) -> None:
        self.calls.append(("pop_colour", count))


def _run(*, is_selected: bool) -> list[tuple[str, object]]:
    imgui = _Imgui()
    with TileBorder(
        cast("Any", imgui),
        LuxTheme.dark(),
        is_selected=is_selected,
    ):
        pass
    return imgui.calls


def test_selected_tile_gets_the_bright_two_pixel_square_border() -> None:
    calls = _run(is_selected=True)
    assert calls[0] == (
        "colour",
        (5, LuxTheme.dark().palette.ink.as_tuple()),
    )
    assert ("var", (1, 2.0)) in calls
    assert ("colour", (6, LuxTheme.dark().palette.frame.as_tuple())) in calls


def test_other_tiles_get_the_dim_border() -> None:
    calls = _run(is_selected=False)
    assert calls[0] == (
        "colour",
        (5, LuxTheme.dark().palette.border.as_tuple()),
    )


@pytest.mark.parametrize(
    ("is_selected", "is_input_owner", "lines"),
    [(False, True, 1), (True, True, 0), (False, False, 0), (True, False, 0)],
)
def test_input_owner_mark_only_when_it_differs_from_selected(
    *, is_selected: bool, is_input_owner: bool, lines: int
) -> None:
    imgui = _NameImgui()

    TileBorder(
        cast("Any", imgui),
        LuxTheme.dark(),
        is_selected=is_selected,
        is_input_owner=is_input_owner,
    ).paint_mark()

    assert len(imgui.draw.lines) == lines


def test_the_mark_is_one_pixel_of_ink_just_inside_the_border() -> None:
    imgui = _NameImgui()
    theme = LuxTheme.dark()

    TileBorder(
        cast("Any", imgui), theme, is_selected=False, is_input_owner=True
    ).paint_mark()

    ink = imgui.get_color_u32(theme.palette.ink.as_tuple())
    assert imgui.draw.lines == [((102.0, 52.0), (498.0, 348.0), ink, 1.0)]


def test_the_name_breaks_the_mark_as_it_breaks_the_border() -> None:
    imgui = _NameImgui()
    border = TileBorder(
        cast("Any", imgui), LuxTheme.dark(), is_selected=False, is_input_owner=True
    )

    border.paint_name("Build log")

    assert imgui.draw.fills[0][1][1] == 50.0 + 2.0 + 1.0


def test_every_push_is_popped() -> None:
    calls = _run(is_selected=True)
    assert calls[-2:] == [("pop_var", 2), ("pop_colour", 2)]


_Point = tuple[float, float]


class _DrawList:
    """Records what a tile's border name draws into the window's draw list."""

    def __init__(self) -> None:
        self.clips: list[tuple[_Point, _Point]] = []
        self.fills: list[tuple[_Point, _Point, int]] = []
        self.texts: list[tuple[_Point, int, str]] = []
        self.lines: list[tuple[_Point, _Point, int, float]] = []

    def push_clip_rect(self, low: Any, high: Any, _intersect: bool) -> None:
        self.clips.append(((low.x, low.y), (high.x, high.y)))

    def pop_clip_rect(self) -> None:
        return None

    def add_rect(self, low: Any, high: Any, colour: int, *, thickness: float) -> None:
        self.lines.append(((low.x, low.y), (high.x, high.y), colour, thickness))

    def add_rect_filled(self, low: Any, high: Any, colour: int) -> None:
        self.fills.append(((low.x, low.y), (high.x, high.y), colour))

    def add_text(self, pos: Any, colour: int, text: str) -> None:
        self.texts.append(((pos.x, pos.y), colour, text))


def _vec2(x: float, y: float) -> Any:
    return SimpleNamespace(x=x, y=y)


class _NameImgui:
    """A scripted ImGui over a tile at (100, 50), 400 wide; counts layout calls."""

    ImVec2 = staticmethod(_vec2)
    Col_ = SimpleNamespace(window_bg="window_bg")
    StyleVar_ = SimpleNamespace(item_spacing=SimpleNamespace(value=4))

    def __init__(self, tile_width: float = 400.0) -> None:
        self.draw = _DrawList()
        self.layout_calls = 0
        self._tile_width = tile_width

    def get_window_draw_list(self) -> _DrawList:
        return self.draw

    def get_window_pos(self) -> Any:
        return SimpleNamespace(x=100.0, y=50.0)

    def get_window_width(self) -> float:
        return self._tile_width

    def calc_text_size(self, text: str) -> Any:
        return SimpleNamespace(x=7.0 * len(text), y=14.0)

    def get_window_height(self) -> float:
        return 300.0

    def get_color_u32(self, colour: tuple[float, ...]) -> int:
        return hash(colour) & 0xFFFF

    def text(self, _text: str) -> None:
        self.layout_calls += 1

    def dummy(self, _size: object) -> None:
        self.layout_calls += 1

    def push_style_var(self, _which: int, _value: object) -> None:
        return None

    def pop_style_var(self) -> None:
        return None


def _name(
    title: str,
    *,
    is_selected: bool = True,
    tile_width: float = 400.0,
) -> _NameImgui:
    imgui = _NameImgui(tile_width)
    border = TileBorder(
        cast("Any", imgui),
        LuxTheme.dark(),
        is_selected=is_selected,
    )
    border.paint_name(title)
    return imgui


def test_the_name_is_drawn_on_the_top_border_line_and_takes_no_row() -> None:
    imgui = _name("Build log")
    (pos, _colour, text) = imgui.draw.texts[0]
    assert text == "Build log"
    # Centred on the 2 px border line: the text's middle is the line's middle.
    assert pos[1] + 14.0 / 2.0 == 50.0 + 2.0 / 2.0
    assert imgui.layout_calls == 0


def test_the_name_breaks_the_border_line_behind_it() -> None:
    imgui = _name("Build log")
    (low, high, _colour) = imgui.draw.fills[0]
    assert low[1] == 50.0
    assert high[1] == 50.0 + 2.0
    assert low[0] < imgui.draw.texts[0][0][0]
    assert high[0] > imgui.draw.texts[0][0][0] + 7.0 * len("Build log")


def test_the_selected_name_is_in_full_text_and_others_are_dim() -> None:
    selected = _name("Build log", is_selected=True)
    other = _name("Build log", is_selected=False)
    assert selected.draw.texts[0][1] != other.draw.texts[0][1]
    assert selected.draw.texts[0][1] == selected.get_color_u32(
        LuxTheme.dark().palette.text.as_tuple()
    )
    assert other.draw.texts[0][1] == other.get_color_u32(
        LuxTheme.dark().palette.dim.as_tuple()
    )


def test_a_long_name_is_elided_to_the_tile_width() -> None:
    title = "pl-2402-keys :: Open issues for the whole release"
    imgui = _name(title, tile_width=120.0)
    (pos, _colour, text) = imgui.draw.texts[0]
    assert text.endswith("\u2026")
    assert title.rpartition(" :: ")[2].startswith(text.removesuffix("\u2026"))
    assert pos[0] + 7.0 * len(text) <= 100.0 + 120.0


def test_a_selected_name_bolds_only_its_last_part() -> None:
    imgui = _name("lux :: Vox", is_selected=True)
    theme = LuxTheme.dark()

    drawn = [(text, colour) for _, colour, text in imgui.draw.texts]

    assert drawn == [
        ("lux :: ", hash(theme.name_for(is_selected=False).as_tuple()) & 0xFFFF),
        ("Vox", hash(theme.name_for(is_selected=True).as_tuple()) & 0xFFFF),
    ]


def test_an_unselected_name_is_drawn_in_one_piece() -> None:
    imgui = _name("lux :: Vox", is_selected=False)

    assert [text for _, _, text in imgui.draw.texts] == ["lux :: Vox"]
