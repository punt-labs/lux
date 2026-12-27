"""A picture inside a tab, a column or a pane takes the room it has, on real ImGui.

The box measured is the invisible button the viewer lays over its picture: it
is what the wheel and the drag act on, and what a zoomed picture is cropped to.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.live_context import LiveContext
from tests.display.images.painted_picture import FakeTextures, picture_file
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping
    from pathlib import Path

type _Spec = dict[str, object]

# Padding, a scrollbar's width and whole-pixel rounding.
_SLACK = 30.0


@dataclass(frozen=True, slots=True)
class _Box:
    """Where one viewer's canvas was painted."""

    left: float
    top: float
    width: float
    height: float

    @property
    def bottom(self) -> float:
        return self.top + self.height


class _Frame:
    """One floating frame on a real Display, and the canvases painted in it."""

    _display: RealImguiPopups
    _folder: Path
    _boxes: dict[str, _Box]

    def __new__(cls, monkeypatch: pytest.MonkeyPatch, folder: Path) -> Self:
        self = super().__new__(cls)
        FakeTextures(monkeypatch)
        self._display = RealImguiPopups(monkeypatch)
        self._display.untile()
        self._folder = folder
        self._boxes = {}
        self._watch_canvases(monkeypatch)
        return self

    def _watch_canvases(self, monkeypatch: pytest.MonkeyPatch) -> None:
        button = imgui.invisible_button

        def record(label: str, size: ImVec2) -> bool:
            pressed = button(label, size)
            if label == "##canvas":
                low = imgui.get_item_rect_min()
                key = imgui.internal.get_current_window().name
                box = _Box(low.x, low.y, size.x, size.y)
                self._boxes[f"{key}@{low.x:.0f},{low.y:.0f}"] = box
            return pressed

        monkeypatch.setattr(imgui, "invisible_button", record)
        self._painted: list[tuple[float, float]] = []
        image = imgui.ImDrawList.add_image

        def painting(
            draw: imgui.ImDrawList,
            texture: imgui.ImTextureRef,
            low: ImVec2,
            high: ImVec2,
        ) -> None:
            self._painted.append((high.x - low.x, high.y - low.y))
            image(draw, texture, low, high)

        monkeypatch.setattr(imgui.ImDrawList, "add_image", painting)

    def picture(self, ident: str) -> _Spec:
        path = picture_file(self._folder, 1280, 800)
        return {"kind": "image", "id": ident, "path": path}

    def show(
        self,
        *specs: Mapping[str, object],
        size: tuple[int, int] | None = (900, 700),
        flags: dict[str, bool] | None = None,
    ) -> None:
        self._display.show_wire("pic", *specs, size=size, flags=flags)
        self._display.frames(10)

    def resize(self, width: float, height: float) -> None:
        imgui.internal.set_window_size(self.window, ImVec2(width, height))
        self._display.frames(10)

    def boxes(self) -> list[_Box]:
        """Return the canvases of one more frame, in paint order."""
        self._boxes.clear()
        self._display.frames(1)
        return list(self._boxes.values())

    def box(self) -> _Box:
        (only,) = self.boxes()
        return only

    def painted(self) -> tuple[float, float]:
        """Return the width and height the one picture was painted at."""
        self._painted.clear()
        self._display.frames(1)
        (only,) = self._painted
        return only

    @property
    def window(self) -> imgui.internal.Window:
        return self._display.frame_window("pic")

    @property
    def bottom(self) -> float:
        """The lowest a canvas can reach without the frame scrolling."""
        return self.window.inner_rect.max.y

    def close(self) -> None:
        self._display.destroy()


@pytest.fixture
def frame(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[_Frame]:
    opened = _Frame(monkeypatch, tmp_path)
    yield opened
    opened.close()


def _text(ident: str) -> _Spec:
    return {"kind": "text", "id": ident, "content": "Board view after the merge."}


def _tabs(*children: _Spec) -> _Spec:
    tab = {"label": "Dark", "children": list(children)}
    return {"kind": "tab_bar", "id": "tabs", "tabs": [tab]}


def _group(ident: str, layout: str, *children: _Spec) -> _Spec:
    return {"kind": "group", "id": ident, "layout": layout, "children": list(children)}


def _assert_fills(frame: _Frame, box: _Box, *, share: float) -> None:
    assert box.width > share * frame.window.size.x - _SLACK
    assert frame.bottom - _SLACK < box.bottom <= frame.bottom
    assert frame.window.scroll_max.y == 0


def test_a_picture_in_a_tab_fills_the_frame(frame: _Frame) -> None:
    frame.show(_tabs(frame.picture("p")))

    _assert_fills(frame, frame.box(), share=1.0)


def test_a_picture_in_a_column_fills_its_column(frame: _Frame) -> None:
    frame.show(_group("g", "columns", _text("t"), frame.picture("p")))

    _assert_fills(frame, frame.box(), share=0.5)


def test_a_picture_in_a_tab_in_a_column_fills_its_column(frame: _Frame) -> None:
    frame.show(_group("g", "columns", _text("t"), _tabs(frame.picture("p"))))

    _assert_fills(frame, frame.box(), share=0.5)


def test_a_picture_in_a_tab_follows_a_resize(frame: _Frame) -> None:
    frame.show(_tabs(frame.picture("p")))

    frame.resize(600, 500)

    _assert_fills(frame, frame.box(), share=1.0)


def test_a_caption_above_leaves_the_picture_the_rest(frame: _Frame) -> None:
    frame.show(_tabs(_text("t"), frame.picture("p")))

    _assert_fills(frame, frame.box(), share=1.0)


def test_a_caption_below_stays_in_view(frame: _Frame) -> None:
    frame.show(_tabs(frame.picture("p"), _text("t")))

    box = frame.box()
    assert box.width > frame.window.size.x - _SLACK
    assert frame.bottom - 80 < box.bottom < frame.bottom - imgui.get_font_size()
    assert frame.window.scroll_max.y == 0


def test_a_caption_after_the_tab_bar_stays_in_view(frame: _Frame) -> None:
    frame.show(_tabs(frame.picture("p")), _text("t"))

    box = frame.box()
    assert frame.bottom - 80 < box.bottom < frame.bottom - imgui.get_font_size()
    assert frame.window.scroll_max.y == 0


@pytest.mark.parametrize("layout", ["rows", "columns"])
def test_pictures_stacked_in_one_flow_keep_their_own_size(
    frame: _Frame, layout: str
) -> None:
    stack = (frame.picture("a"), frame.picture("b"))
    frame.show(_tabs(*stack) if layout == "rows" else _group("g", layout, *stack))

    boxes = frame.boxes()

    tallest = 18 * imgui.get_font_size()
    if layout == "rows":
        assert [box.height <= tallest + 1 for box in boxes] == [True, True]
    else:  # side by side, each has a column to itself
        assert [box.bottom > frame.bottom - _SLACK for box in boxes] == [True, True]


def test_two_split_panes_each_give_their_picture_the_width(frame: _Frame) -> None:
    split = {
        "kind": "group",
        "id": "s",
        "layout": "rows",
        "split_ratio": 0.5,
        "children": [frame.picture("a"), frame.picture("b")],
    }
    frame.show(split)

    boxes = frame.boxes()

    widest = frame.window.size.x - 2 * _SLACK
    assert [box.width > widest for box in boxes] == [True, True]


@pytest.mark.parametrize("flags", [None, {"auto_resize": True}])
def test_a_frame_sizing_itself_holds_its_size(
    frame: _Frame, flags: dict[str, bool] | None
) -> None:
    frame.show(_tabs(frame.picture("p")), size=None, flags=flags)
    settled = (frame.window.size.x, frame.window.size.y)

    for _ in range(3):
        frame.boxes()

    assert (frame.window.size.x, frame.window.size.y) == settled
    assert frame.box().height > 100


def _rows(ident: str, count: int) -> _Spec:
    lines = [_text(f"{ident}-{n}") for n in range(count)]
    return _group(ident, "rows", *lines)


@pytest.mark.parametrize("is_below", [True, False], ids=["below", "above"])
@pytest.mark.parametrize("rows", [3, 80], ids=["short", "tall"])
def test_a_captioned_column_picture_ignores_the_other_column(
    frame: _Frame, rows: int, *, is_below: bool
) -> None:
    stack = [frame.picture("p"), _text("cap")]
    column = _group("c", "rows", *(stack if is_below else stack[::-1]))
    frame.show(_group("g", "columns", _rows("list", rows), column))

    box = frame.box()

    if is_below:  # the box ends at the picture, so the caption follows it
        assert box.height == pytest.approx(box.width / 1.6, abs=1)
    else:
        assert frame.bottom - imgui.get_frame_height() < box.bottom <= frame.bottom
    assert frame.painted() == pytest.approx((box.width, box.width / 1.6), abs=1)
    assert (frame.window.scroll_max.y > 0) == (rows == 80)


@pytest.mark.parametrize("flags", [None, {"auto_resize": True}])
def test_a_lone_tab_picture_opens_large_in_a_frame_sizing_itself(
    frame: _Frame, flags: dict[str, bool] | None
) -> None:
    frame.show(_tabs(frame.picture("p")), size=None, flags=flags)

    box = frame.box()

    assert box.width > 550
    assert box.width / box.height == pytest.approx(1.6, rel=0.1)
    assert frame.window.scroll_max.y == 0
    assert frame.box() == box


@pytest.mark.parametrize("flags", [None, {"auto_resize": True}])
def test_a_captioned_tab_picture_opens_at_its_opening_size(
    frame: _Frame, flags: dict[str, bool] | None
) -> None:
    frame.show(_tabs(frame.picture("p"), _text("t")), size=None, flags=flags)
    wide = 28 * imgui.get_font_size()

    painted = frame.painted()

    assert painted == pytest.approx((wide, wide / 1.6), abs=1)
    assert frame.painted() == painted


@pytest.mark.parametrize("flags", [None, {"auto_resize": True}])
@pytest.mark.parametrize("holder", ["bare", "tabbed"])
def test_tall_content_above_never_shrinks_the_picture_below_its_own_size(
    frame: _Frame, flags: dict[str, bool] | None, holder: str
) -> None:
    content = [*(_text(f"t{n}") for n in range(20)), frame.picture("p")]
    specs = [_tabs(*content)] if holder == "tabbed" else content
    frame.show(*specs, size=None, flags=flags)
    wide = 28 * imgui.get_font_size()

    painted = frame.painted()
    width = frame.window.size.x

    assert painted == pytest.approx((wide, wide / 1.6), abs=1)
    assert width > wide
    for _ in range(30):
        assert frame.painted() == painted
    assert frame.window.size.x == width


def _floating(kind: str, *children: _Spec) -> _Spec:
    spec: _Spec = {"kind": kind, "id": "over", "title": "Notes"}
    if kind == "window":
        spec.update(x=300, y=80, width=400, height=500)
    # A dialog holds buttons alone.
    return spec if kind == "dialog" else {**spec, "children": list(children)}


def _column(*children: _Spec) -> _Spec:
    """A column beside a caption, where a picture fills and reserves below."""
    return _group("g", "columns", _text("beside"), _group("c", "rows", *children))


@pytest.mark.parametrize("kind", ["window", "dialog", "modal"])
def test_a_floating_element_after_a_picture_takes_none_of_its_room(
    frame: _Frame, kind: str
) -> None:
    frame.show(_column(frame.picture("p")))
    alone = frame.painted()

    # A fresh id, so no view state carries over.
    frame.show(_column(frame.picture("q"), _floating(kind, _rows("r", 20))))

    assert frame.painted() == alone


def test_a_picture_in_a_window_fills_that_window(frame: _Frame) -> None:
    frame.show(_column(_floating("window", frame.picture("p"))))
    alone = frame.painted()

    frame.show(_column(_floating("window", frame.picture("q")), _rows("after", 12)))

    assert frame.painted() == alone


def test_a_lone_picture_keeps_its_opening_size_on_a_short_display(
    frame: _Frame,
) -> None:
    imgui.get_io().display_size = ImVec2(1000, 360)
    frame.show(_tabs(frame.picture("p")), size=None, flags={"auto_resize": True})
    wide = 28 * imgui.get_font_size()

    assert frame.painted() == pytest.approx((wide, wide / 1.6), abs=1)


_SHUT = {
    "kind": "collapsing_header",
    "id": "more",
    "label": "More",
    "open": False,
    "children": [],
}


@pytest.mark.parametrize(
    "after",
    [[_SHUT], [{"kind": "separator"}], [_text("t"), {"kind": "separator"}]],
    ids=["shut-header", "separator", "separator-last"],
)
def test_nothing_under_a_filling_picture_is_pushed_out_of_view(
    frame: _Frame, after: list[_Spec]
) -> None:
    frame.show(_column(frame.picture("p"), *after))

    assert frame.window.scroll_max.y == 0


@pytest.mark.parametrize("outside", ["heading", "picture"])
def test_a_picture_alone_in_a_pane_fills_it_whatever_is_outside(
    frame: _Frame, outside: str
) -> None:
    above = _text("h") if outside == "heading" else frame.picture("o")
    split = {
        "kind": "group",
        "id": "s",
        "layout": "rows",
        "split_ratio": 0.7,
        "children": [frame.picture("p"), _text("side")],
    }
    frame.show(above, split, size=(900, 700))

    inside = frame.boxes()[-1]
    # The pane is the innermost child window holding the canvas.
    pane = min(
        (
            w
            for w in LiveContext().windows
            if w.flags & imgui.WindowFlags_.child_window.value
            and w.inner_rect.contains(ImVec2(inside.left, inside.top))
        ),
        key=lambda w: w.size.x * w.size.y,
    )

    assert inside.width > pane.inner_rect.get_width() - _SLACK
    assert inside.bottom > pane.inner_rect.max.y - _SLACK
