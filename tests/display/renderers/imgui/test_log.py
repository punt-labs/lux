"""The log element under real ImGui: clipping, colour, filter-as-you-type, follow.

Nothing stubs ImGui. A production ``RenderLoop`` receives the log the way the
Hub's pushes deliver it; frames step between ``new_frame`` and ``render``.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import final

import pytest
from imgui_bundle import imgui

from punt_lux.display import RenderLoop
from punt_lux.display.live_context import LiveContext
from punt_lux.display.renderers.imgui.log_palette import LogPalette
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements.button import ButtonElement
from punt_lux.wire.model.elements.element_union import Element
from punt_lux.wire.model.elements.group import GroupElement
from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.identity import HubId

_HUB = HubId("hub.example.com", 4242)
_FRAME = "logs"
_SCENE = "scene-logs"


@final
class _Screen:
    """A headless display holding one log scene."""

    _loop: RenderLoop

    def __new__(cls) -> _Screen:
        self = super().__new__(cls)
        imgui.create_context()
        io = imgui.get_io()
        io.set_ini_filename(None)
        io.display_size = imgui.ImVec2(900.0, 700.0)
        io.config_flags |= imgui.ConfigFlags_.docking_enable.value
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
        self._loop = RenderLoop("/tmp/test-lux-log-real.sock")
        self._loop._tiles.set_tiling(on=False)  # the frame keeps its declared size
        return self

    def push(self, log: LogElement) -> None:
        self.push_all(log)

    def push_all(
        self, *elements: Element, frame_size: tuple[int, int] | None = None
    ) -> None:
        msg = SceneMessage(
            frame_size=frame_size,
            id=_SCENE,
            elements=list(elements),
            frame_id=_FRAME,
            frame_owner_facts=(("Client", "lux"),),
        )
        self._loop._wrap_abc_elements(msg)
        self._loop._scenes.handle_framed_scene(msg, owner_fd=1, hub=_HUB)

    def frames(self, count: int = 1) -> None:
        for _ in range(count):
            imgui.get_io().delta_time = 1 / 60
            imgui.new_frame()
            self._loop._render_scene()
            imgui.render()

    def vertices(self) -> int:
        return int(imgui.get_io().metrics_render_vertices)

    def frame_window(self) -> imgui.internal.Window:
        windows = LiveContext().windows
        return next(
            w for w in windows if w.name.startswith("logs##") and "/" not in w.name
        )

    def log_window(self) -> imgui.internal.Window:
        windows = LiveContext().windows
        return next(w for w in windows if "##log_log" in w.name and w.was_active)

    def wheel_up_over(self, window: imgui.internal.Window) -> None:
        """Spin the mouse wheel upward over ``window``, as a user scrolling up does."""
        io = imgui.get_io()
        io.add_mouse_pos_event(
            window.pos.x + window.size.x / 2, window.pos.y + window.size.y / 2
        )
        self.frames(2)
        for _ in range(3):
            io.add_mouse_wheel_event(0.0, 100.0)
            self.frames(2)

    def type_filter(self, text: str) -> None:
        """Store ``text`` as the filter, exactly as typing into the box does."""
        state = self._loop._scenes.widget_state_for(_SCENE, _HUB)
        assert state is not None
        state.set("log:log_filter", text)
        self.frames(2)

    def destroy(self) -> None:
        imgui.destroy_context()


@pytest.fixture
def screen() -> Iterator[_Screen]:
    shown = _Screen()
    yield shown
    shown.destroy()


def _log(count: int, **extra: object) -> LogElement:
    lines = [
        {"level": "error" if i % 100 == 0 else "info", "text": f"event {i}"}
        for i in range(count)
    ]
    return LogElement.from_dict({"kind": "log", "id": "log", "lines": lines, **extra})


def test_ten_thousand_lines_paint_like_ten(screen: _Screen) -> None:
    screen.push(_log(10))
    screen.frames(4)
    small = screen.vertices()
    screen.push(_log(10_000))
    screen.frames(4)
    big = screen.vertices()
    # Clipped: 10,000 lines cost no more than a screenful of vertices.
    assert big < small * 4


def _vertices_in(color: imgui.ImVec4) -> int:
    """Count the vertices of the last frame drawn in exactly ``color``."""
    packed = imgui.get_color_u32(color)
    lists = imgui.get_draw_data().cmd_lists
    return sum(
        1
        for index in range(len(lists))
        for vertex in lists[index].vtx_buffer
        if vertex.col == packed
    )


def test_a_log_in_a_content_fit_frame_shows_a_readable_number_of_rows(
    screen: _Screen,
) -> None:
    screen.push(_log(500))
    screen.frames(30)
    height = screen.log_window().size.y
    assert height >= 16 * imgui.get_text_line_height_with_spacing()


def test_a_log_in_a_content_fit_frame_is_wide_enough_for_a_log_line(
    screen: _Screen,
) -> None:
    screen.push(_log(500))
    screen.frames(30)
    width = screen.log_window().size.x
    assert width >= imgui.calc_text_size("0" * 80).x


def test_a_button_under_the_log_stays_inside_the_frame(screen: _Screen) -> None:
    button = ButtonElement.from_dict({"kind": "button", "id": "b", "label": "Clear"})
    screen.push_all(_log(500), button, frame_size=(800, 600))
    screen.frames(30)
    frame, view = screen.frame_window(), screen.log_window()
    room = imgui.get_text_line_height_with_spacing()
    assert view.pos.y + view.size.y + room <= frame.pos.y + frame.size.y


def test_a_log_with_nothing_below_takes_the_room_left(screen: _Screen) -> None:
    screen.push_all(_log(500), frame_size=(800, 600))
    screen.frames(30)
    frame, view = screen.frame_window(), screen.log_window()
    assert view.pos.y + view.size.y >= frame.pos.y + frame.size.y - 40


def test_a_log_beside_another_log_stays_inside_its_column(screen: _Screen) -> None:
    group = GroupElement.from_dict(
        {
            "kind": "group",
            "id": "g",
            "layout": "columns",
            "children": [
                {"kind": "log", "id": "log", "lines": ["x"] * 50},
                {"kind": "log", "id": "other", "lines": ["y"] * 50},
            ],
        }
    )
    screen.push_all(group, frame_size=(800, 600))
    screen.frames(30)
    frame, view = screen.frame_window(), screen.log_window()
    assert view.pos.x + view.size.x <= frame.pos.x + frame.size.x / 2 + 1.0


def test_error_lines_are_drawn_in_the_error_colour(screen: _Screen) -> None:
    screen.push(_log(5))  # line 0 is an error, lines 1-4 are info
    screen.frames(4)
    assert _vertices_in(LogPalette.color("error")) > 0


def test_a_log_with_no_errors_draws_nothing_in_the_error_colour(
    screen: _Screen,
) -> None:
    screen.push(
        LogElement.from_dict(
            {"kind": "log", "id": "log", "lines": ["a", "b", "c"]},
        )
    )
    screen.frames(4)
    assert _vertices_in(LogPalette.color("error")) == 0


def test_following_keeps_the_newest_line_in_view(screen: _Screen) -> None:
    log = _log(500)
    screen.push(log)
    screen.frames(5)
    window = screen.log_window()
    assert window.scroll_max.y > 0
    assert window.scroll.y == pytest.approx(window.scroll_max.y, abs=1.0)
    log.apply_patch({"append_lines": [{"level": "info", "text": "newest"}] * 40})
    screen.push(log)
    screen.frames(5)
    window = screen.log_window()
    assert window.scroll.y == pytest.approx(window.scroll_max.y, abs=1.0)


def test_scrolling_up_pauses_following(screen: _Screen) -> None:
    log = _log(500)
    screen.push(log)
    screen.frames(5)
    window = screen.log_window()
    screen.wheel_up_over(window)
    assert screen.log_window().scroll.y < window.scroll_max.y - 50.0
    log.apply_patch({"append_lines": [{"level": "info", "text": "newest"}] * 40})
    screen.push(log)
    screen.frames(5)
    window = screen.log_window()
    assert window.scroll.y < window.scroll_max.y - 50.0


def test_filter_narrows_the_painted_lines_as_you_type(screen: _Screen) -> None:
    screen.push(_log(2000))
    screen.frames(4)
    before = screen.vertices()
    screen.type_filter("event 1999")
    after = screen.vertices()
    assert after < before


def test_a_filter_that_matches_nothing_says_so(screen: _Screen) -> None:
    screen.push(_log(50))
    screen.frames(4)
    dim = imgui.get_style().color_(imgui.Col_.text_disabled)
    screen.type_filter("zzzz")  # the hint is gone; only the status line is dim
    assert _vertices_in(dim) > 0


def test_a_line_with_newlines_paints_as_one_row_per_line(screen: _Screen) -> None:
    folded = LogElement.from_dict(
        {"kind": "log", "id": "log", "lines": ["a\nb\nc"] * 400}
    )
    screen.push(folded)
    screen.frames(5)
    folded_height = screen.log_window().scroll_max.y
    flat = LogElement.from_dict({"kind": "log", "id": "log", "lines": ["a"] * 1200})
    screen.push(flat)
    screen.frames(5)
    # Equal heights mean every row, folded or not, is one text line tall, so the
    # clipper's even-row assumption holds.
    assert folded_height == pytest.approx(screen.log_window().scroll_max.y, abs=1.0)


def test_a_valid_log_is_accepted_by_show_and_painted_by_render(
    screen: _Screen,
) -> None:
    log = _log(5)
    assert log.validate() == ()
    screen.push(log)
    screen.frames(4)
    assert _vertices_in(LogPalette.color("error")) > 0


def test_a_log_with_no_capacity_fails_show_validation_and_still_paints_safely(
    screen: _Screen,
) -> None:
    log = _log(5, max_lines=0)
    assert log.validate() != ()  # show refuses it before the Hub stores it
    screen.push(log)  # a copy that arrives anyway must not break the frame
    screen.frames(4)
    assert _vertices_in(LogPalette.color("error")) > 0
