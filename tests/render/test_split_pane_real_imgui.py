"""The split pane over real ImGui: drag, wheel, narrow windows, and memory.

No ImGui call is mocked. One window and the split's real renderer are driven for
whole frames with queued mouse events; the two panes hold probes that record the
region ImGui gave them.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Literal
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui

from punt_lux.display.frame_presentation import FramePresentation
from punt_lux.display.markdown_host import MarkdownHost
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.text_renderer import TextRenderer
from punt_lux.display.replica.frame import Frame
from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.settings import SettingsFile, SettingsStore
from punt_lux.display.settings.split_positions import SplitPositions
from punt_lux.wire.model import GroupElement, SceneMessage
from punt_lux.wire.model.elements.split_pane import SplitPaneElement
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.renderer import Renderer

type Layout = Literal["rows", "columns"]


class _Probe:
    """A pane's content: record its region and overflow it so it can scroll."""

    def __init__(self) -> None:
        self.x = 0.0
        self.y = 0.0
        self.width = 0.0
        self.height = 0.0
        self.scroll = 0.0

    def begin(self) -> bool:
        pos, size = imgui.get_window_pos(), imgui.get_window_size()
        self.x, self.y, self.width, self.height = pos.x, pos.y, size.x, size.y
        self.scroll = imgui.get_scroll_y()
        return True

    def paint(self) -> None:
        for line in range(100):
            imgui.text(f"line {line}")

    def end(self, *, opened: bool) -> None:
        _ = opened


def _ignore_error(_severity: str, _message: str, _context: str) -> None:
    """Drop a settings warning."""


class _Display:
    """One Display's renderers over a split pane, painted into one window."""

    def __init__(
        self,
        *,
        layout: Layout = "columns",
        ratio: float = 0.28,
        width: float = 1000.0,
        settings: Path | None = None,
    ) -> None:
        self.width = width
        self.overflow = 0.0
        self.painted: list[tuple[imgui.ImVec2, int]] = []
        self.probes = {"first": _Probe(), "second": _Probe()}
        store = SettingsStore()
        if settings is not None:
            store.keep_in(SettingsFile(settings), _ignore_error)
        self.factory = ImGuiRendererFactory(
            widget_state=WidgetState(TableStates()),
            popups=PopupLedger(),
            texture_cache=MagicMock(),
            emit=lambda _msg: None,
            markdown_host=MarkdownHost.detached(),
            split_positions=SplitPositions(store),
        )
        self.factory.enter_scene(HubId.stub(), "files", None)
        self.split = self.show(layout=layout, ratio=ratio)

    def show(self, *, layout: Layout = "columns", ratio: float = 0.28):
        """Replace the split with freshly built elements, as a re-show does."""
        self.split = SplitPaneElement(
            id="browser",
            top=TextElement(id="first", content="first"),
            bottom=TextElement(id="second", content="second"),
            default_ratio=ratio,
            layout=layout,
        )
        self.split.bind_renderer_factory(self._renderer)
        return self.split

    def _renderer(self, elem: object) -> Renderer:
        if isinstance(elem, TextElement):
            return self.probes[elem.id]
        return self.factory(elem)

    @property
    def first(self) -> _Probe:
        return self.probes["first"]

    @property
    def second(self) -> _Probe:
        return self.probes["second"]

    def frame(self, count: int = 3) -> None:
        for _ in range(count):
            imgui.get_io().delta_time = 1 / 60
            imgui.new_frame()
            imgui.set_next_window_pos(imgui.ImVec2(0, 0))
            imgui.set_next_window_size(imgui.ImVec2(self.width, 600))
            imgui.begin("files", flags=imgui.WindowFlags_.no_title_bar.value)
            self.split.render()
            self.overflow = imgui.get_scroll_max_y()
            drawn = imgui.get_window_draw_list().vtx_buffer
            self.painted = [
                (imgui.ImVec2(v.pos.x, v.pos.y), v.col)
                for v in (drawn[i] for i in range(drawn.size()))
            ]
            imgui.end()
            imgui.render()

    def divider(self) -> tuple[float, float]:
        """Return a point on the divider."""
        if self.split.layout == "columns":
            return ((self.first.x + self.first.width + self.second.x) / 2, 300.0)
        return (500.0, (self.first.y + self.first.height + self.second.y) / 2)

    def drag(self, dx: float, dy: float = 0.0) -> None:
        x, y = self.divider()
        io = imgui.get_io()
        io.add_mouse_pos_event(x, y)
        self.frame()
        io.add_mouse_button_event(0, True)
        self.frame()
        io.add_mouse_pos_event(x + dx, y + dy)
        self.frame()
        io.add_mouse_button_event(0, False)
        self.frame()

    def wheel_over(self, probe: _Probe) -> None:
        io = imgui.get_io()
        io.add_mouse_pos_event(probe.x + probe.width / 2, probe.y + 100.0)
        self.frame()
        io.add_mouse_wheel_event(0.0, -3.0)
        self.frame()


@pytest.fixture(autouse=True)
def imgui_context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1280, 800)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield
    imgui.destroy_context()


def test_columns_put_the_panes_side_by_side() -> None:
    display = _Display()
    display.frame()
    first, second = display.first, display.second
    assert first.y == second.y
    assert first.x + first.width < second.x
    assert first.width == pytest.approx(0.28 * (1000 - 16 - 9), abs=2)
    assert second.x + second.width <= 1000


def test_dragging_the_divider_moves_it() -> None:
    display = _Display()
    display.frame()
    before = display.first.width
    display.drag(120.0)
    assert display.first.width == pytest.approx(before + 120.0, abs=2)


def test_each_side_scrolls_alone_under_the_wheel() -> None:
    display = _Display()
    display.frame()
    display.wheel_over(display.first)
    moved = display.first.scroll
    assert moved > 0
    assert display.second.scroll == 0
    display.wheel_over(display.second)
    assert display.first.scroll == moved
    assert display.second.scroll > 0


def test_the_dragged_position_beats_the_program_on_a_re_show() -> None:
    display = _Display()
    display.frame()
    display.drag(120.0)
    wide = display.first.width
    display.factory.widget_state = WidgetState(TableStates())
    display.show(ratio=0.5)
    display.frame()
    assert display.first.width == pytest.approx(wide, abs=1)


@pytest.mark.parametrize("layout", ["columns", "rows"])
def test_the_dragged_position_survives_a_display_restart(
    tmp_path: Path, layout: Layout
) -> None:
    path = tmp_path / "display.toml"
    display = _Display(layout=layout, ratio=0.4, settings=path)
    display.frame()
    display.drag(100.0, 80.0)
    size = (display.first.width, display.first.height)
    restarted = _Display(layout=layout, ratio=0.4, settings=path)
    restarted.frame()
    assert (restarted.first.width, restarted.first.height) == pytest.approx(size, abs=1)
    assert '"split:files/browser"' in path.read_text()


def test_a_click_on_the_divider_saves_nothing(tmp_path: Path) -> None:
    path = tmp_path / "display.toml"
    display = _Display(settings=path)
    display.frame()
    display.drag(0.0)
    assert not path.exists()


def test_neither_side_goes_below_its_floor() -> None:
    display = _Display()
    display.frame()
    display.drag(-900.0)
    assert display.first.width == pytest.approx(220, abs=1)
    display.drag(900.0)
    assert display.second.width == pytest.approx(260, abs=1)


def test_a_window_too_narrow_for_both_floors_shares_it_between_them() -> None:
    display = _Display(width=400.0)
    display.frame()
    usable = 400 - 16 - 9
    assert display.first.width == pytest.approx(usable * 220 / 480, abs=2)
    assert display.first.x + display.first.width < display.second.x
    assert display.second.x + display.second.width <= 400


def test_the_position_follows_the_scene_across_connections(tmp_path: Path) -> None:
    path = tmp_path / "display.toml"
    display = _Display(settings=path)
    display.factory.enter_scene(HubId.stub(), "c0ffee\x1ffiles", None)
    display.frame()
    display.drag(120.0)
    wide = display.first.width
    restarted = _Display(settings=path)
    restarted.factory.enter_scene(HubId.stub(), "decade\x1ffiles", None)
    restarted.frame()
    assert restarted.first.width == pytest.approx(wide, abs=1)
    assert '"split:files/browser"' in path.read_text()


@pytest.mark.parametrize("layout", ["columns", "rows"])
def test_the_panes_fit_their_window_without_scrolling_it(layout: Layout) -> None:
    display = _Display(layout=layout)
    display.frame()
    assert display.overflow == 0


def _split_frame(layout: Layout, size: tuple[int, int] | None = None) -> Frame:
    split = SplitPaneElement(
        id="s",
        top=TextElement(id="first", content="first"),
        bottom=TextElement(id="second", content="second"),
        layout=layout,
    )
    scene = SceneMessage(
        id="s1", elements=[GroupElement(id="g", children=[split])], frame_id="f1"
    )
    return Frame(
        hub=HubId.stub(),
        frame_id="f1",
        title="F",
        owner_fds=set(),
        scenes={"s1": scene},
        scene_order=["s1"],
        initial_size=size,
        generation=FrameGeneration.never_shown(),
    )


@pytest.mark.parametrize("layout", ["columns", "rows"])
def test_a_frame_holding_a_split_opens_wide_enough_to_read(layout: Layout) -> None:
    frame = _split_frame(layout)
    assert FramePresentation.initial_size(frame, imgui) == (900.0, 600.0)
    assert not FramePresentation.is_content_fit(frame)


def test_the_size_a_program_sends_beats_the_split_default() -> None:
    frame = _split_frame("columns", (500, 400))
    assert FramePresentation.initial_size(frame, imgui) == (500.0, 400.0)


def _line_between(display: _Display) -> tuple[float, set[int]]:
    """Return the thickness and colours of what is painted between the panes."""
    axis = "x" if display.split.layout == "columns" else "y"
    first = display.first
    start = first.x + first.width if axis == "x" else first.y + first.height
    end = getattr(display.second, axis)
    painted = [v for v in display.painted if start < getattr(v[0], axis) < end]
    across = [getattr(pos, axis) for pos, _ in painted]
    return max(across) - min(across), {colour for _, colour in painted}


@pytest.mark.parametrize("layout", ["columns", "rows"])
def test_the_divider_is_a_thin_line_that_answers_the_pointer(layout: Layout) -> None:
    display = _Display(layout=layout, ratio=0.4)
    display.frame()
    io = imgui.get_io()
    thickness, rest = _line_between(display)
    x, y = display.divider()
    off = (x + 4.0, y) if layout == "columns" else (x, y + 4.0)
    io.add_mouse_pos_event(*off)
    display.frame(6)
    _, hovered = _line_between(display)
    io.add_mouse_button_event(0, True)
    display.frame()
    _, held = _line_between(display)
    assert thickness == pytest.approx(1.0)
    assert len({*rest, *hovered, *held}) == 3


_SENTENCE = "Cannot list files: git failed. Run git status in the folder to see why."


class _Words(_Probe):
    """A pane holding one wrapped sentence, under an optional wider line."""

    def __init__(self, *, wide: bool) -> None:
        super().__init__()
        self.wide = wide
        self.scroll_to = 0.0
        self.sideways = 0.0
        self.edge = 0.0
        self.right = 0.0
        self.tall = 0.0

    def paint(self) -> None:
        if self.wide:
            imgui.text("w" * 200)
        imgui.set_scroll_x(self.scroll_to)
        TextRenderer().render(TextElement(id="words", content=_SENTENCE))
        self.right = imgui.get_item_rect_max().x
        self.tall = imgui.get_item_rect_size().y
        pad = imgui.get_style().window_padding.x
        self.edge = self.x + self.width - pad
        self.sideways = imgui.get_scroll_max_x()


def _words_on_the_left(*, wide: bool, scroll_to: float = 0.0) -> _Words:
    display = _Display(ratio=0.22)
    words = _Words(wide=wide)
    words.scroll_to = scroll_to
    display.probes["first"] = words
    display.frame(6)
    return words


def test_a_long_line_wraps_inside_its_pane() -> None:
    words = _words_on_the_left(wide=False)
    assert words.width == pytest.approx(220, abs=1)
    assert words.right <= words.edge
    assert words.sideways == 0


@pytest.mark.parametrize("scroll_to", [0.0, 150.0])
def test_wrapped_text_beside_a_wide_line_ends_at_the_visible_edge(
    scroll_to: float,
) -> None:
    words = _words_on_the_left(wide=True, scroll_to=scroll_to)
    assert words.sideways > 0
    assert words.right <= words.edge
    assert words.tall > 1.5 * imgui.get_font_size()


def test_a_long_line_in_a_window_that_does_not_scroll_sideways_wraps_as_before() -> (
    None
):
    display = _Display()
    widths: list[float] = []

    class _Both(_Words):
        def paint(self) -> None:
            imgui.begin_child("plain", imgui.ImVec2(200, 200))
            TextRenderer().render(TextElement(id="ours", content=_SENTENCE))
            widths.append(imgui.get_item_rect_size().x)
            imgui.text_wrapped(_SENTENCE)
            widths.append(imgui.get_item_rect_size().x)
            imgui.end_child()

    display.probes["first"] = _Both(wide=False)
    display.frame()
    assert widths[-2] == widths[-1]
