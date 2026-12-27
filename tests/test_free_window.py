"""FreeWindow -- where and how big a frame the layout leaves free opens."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.free_window import FreeWindow
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.geometry import Rect

if TYPE_CHECKING:
    from punt_lux.display.replica import Frame


def _free_window() -> FreeWindow:
    cap = FreeWindow.size_cap(SimpleNamespace(x=2000.0, y=1000.0))
    return FreeWindow(cap, Rect(0.0, 0.0, 0.0, 0.0), ContentFits())


def _frame(*elements: object) -> Frame:
    scene = SimpleNamespace(elements=list(elements))
    return cast("Frame", SimpleNamespace(cascade_index=0, scenes={"s": scene}))


def test_a_markdown_frame_may_open_as_tall_as_the_work_area_allows() -> None:
    page = MarkdownElement(id="doc", content="# A page")
    assert _free_window().max_height(_frame(page)) == 1000.0 - 40.0 - 16.0


def test_any_other_frame_still_stops_at_the_cap() -> None:
    assert _free_window().max_height(_frame()) == 750.0
