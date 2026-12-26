"""TileName sets a tile's name into its top border line."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, NamedTuple, cast

import pytest

from punt_lux.display.fonts import FontLoader
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.tile_name import TileName

if TYPE_CHECKING:
    from collections.abc import Generator

_THEME = LuxTheme.dark()
_TITLE = "host :: Terminals :: Build"
_CHAR = 7.0
_LINE_HEIGHT = 14.0
_LEFT = 100.0
_TOP = 50.0
_WIDTH = 600.0


class _Vec(NamedTuple):
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class _Text:
    text: str
    colour: object
    face: str
    at: _Vec


@dataclass(frozen=True, slots=True)
class _Fill:
    low: _Vec
    high: _Vec
    colour: object


class _Draw:
    """A window draw list, recording what is put in it and in which face."""

    def __init__(self) -> None:
        self.face = "regular"
        self.ops: list[str] = []
        self.texts: list[_Text] = []
        self.fills: list[_Fill] = []
        self.clips: list[tuple[_Vec, _Vec]] = []

    def push_clip_rect(self, low: _Vec, high: _Vec, _intersect: bool) -> None:
        self.ops.append("push")
        self.clips.append((low, high))

    def add_rect_filled(self, low: _Vec, high: _Vec, colour: object) -> None:
        self.ops.append("fill")
        self.fills.append(_Fill(low, high, colour))

    def add_text(self, at: _Vec, colour: object, text: str) -> None:
        self.ops.append("text")
        self.texts.append(_Text(text, colour, self.face, at))

    def pop_clip_rect(self) -> None:
        self.ops.append("pop")


class _Imgui:
    ImVec2 = _Vec

    def __init__(self, width: float) -> None:
        self.draw = _Draw()
        self._width = width

    def get_window_width(self) -> float:
        return self._width

    def get_window_pos(self) -> _Vec:
        return _Vec(_LEFT, _TOP)

    def calc_text_size(self, text: str) -> _Vec:
        return _Vec(_CHAR * len(text), _LINE_HEIGHT)

    def get_window_draw_list(self) -> _Draw:
        return self.draw

    def get_color_u32(self, colour: object) -> object:
        return colour


def _paint(
    monkeypatch: pytest.MonkeyPatch,
    title: str,
    *,
    is_selected: bool,
    width: float = _WIDTH,
) -> _Draw:
    imgui = _Imgui(width)

    @contextmanager
    def bold() -> Generator[None]:
        imgui.draw.face = "bold"
        yield
        imgui.draw.face = "regular"

    monkeypatch.setattr(FontLoader, "header_face", bold)
    TileName(cast("Any", imgui), _THEME, is_selected=is_selected).paint(title)
    return imgui.draw


def test_a_selected_tile_dims_the_lead_and_bolds_the_last_part(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lead, last = _paint(monkeypatch, _TITLE, is_selected=True).texts

    assert (lead.text, lead.colour, lead.face) == (
        "host :: Terminals :: ",
        _THEME.palette.dim.as_tuple(),
        "regular",
    )
    assert (last.text, last.colour, last.face) == (
        "Build",
        _THEME.palette.text.as_tuple(),
        "bold",
    )
    assert last.at == _Vec(lead.at.x + _CHAR * len(lead.text), lead.at.y)


def test_an_unselected_tile_draws_the_whole_name_dim_and_regular(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (name,) = _paint(monkeypatch, _TITLE, is_selected=False).texts

    assert (name.text, name.colour, name.face) == (
        _TITLE,
        _THEME.palette.dim.as_tuple(),
        "regular",
    )


def test_a_selected_name_with_no_parts_is_drawn_whole_as_the_last_part(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    (name,) = _paint(monkeypatch, "Build", is_selected=True).texts

    assert (name.text, name.colour, name.face) == (
        "Build",
        _THEME.palette.text.as_tuple(),
        "bold",
    )


@pytest.mark.parametrize("is_selected", [True, False])
def test_a_name_too_long_for_the_tile_is_cut_and_stays_inside(
    monkeypatch: pytest.MonkeyPatch, *, is_selected: bool
) -> None:
    title = "host :: Terminals :: Build of the whole release, every package"
    width = 240.0

    draw = _paint(monkeypatch, title, is_selected=is_selected, width=width)

    shown = "".join(text.text for text in draw.texts)
    assert shown.endswith("\u2026")
    assert title.rpartition(" :: ")[2].startswith(shown.removesuffix("\u2026"))
    final = draw.texts[-1]
    edge = _LEFT + width - Scale.px(14.0)
    assert final.at.x + _CHAR * len(final.text) <= edge
    assert draw.clips[0][1].x <= edge


@pytest.mark.parametrize("is_selected", [True, False])
def test_the_border_line_is_filled_behind_the_name_and_the_clip_popped(
    monkeypatch: pytest.MonkeyPatch, *, is_selected: bool
) -> None:
    draw = _paint(monkeypatch, _TITLE, is_selected=is_selected)

    (fill,) = draw.fills
    final = draw.texts[-1]
    assert fill.colour == _THEME.palette.frame.as_tuple()
    assert fill.low.y == _TOP
    assert fill.high.y == _TOP + Scale.px(_THEME.TILE_BORDER)
    assert fill.low.x < draw.texts[0].at.x
    assert fill.high.x > final.at.x + _CHAR * len(final.text)
    assert draw.ops[:2] == ["push", "fill"]
    assert draw.ops[-1] == "pop"
    assert draw.ops.count("push") == draw.ops.count("pop") == 1
