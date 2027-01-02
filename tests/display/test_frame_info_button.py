"""The title-bar info button: drawn on an expanded frame only, opens the popup.

Painted on the window's own draw list and hit-tested by raw mouse position --
a title bar sits outside a window's content-area clip rect, so a normal
ImGui item there (``small_button`` included) is silently culled before it
ever draws or can be clicked. Mirrors ``test_dock_bar.py``'s fake for the
identical reason (``DockPill``'s draw-list-plus-manual-hit-test pattern).

Extends the ``_render_single_frame`` fixture from
``tests/test_frame_geometry_timing.py``.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Self

from punt_lux.display import RenderLoop
from punt_lux.display.content_fits import ContentFits
from punt_lux.display.frame_controls import FrameControls
from punt_lux.display.free_window import FreeWindow
from punt_lux.display.geometry_capture import GeometryCapture
from punt_lux.display.replica.frame import Frame
from punt_lux.display.replica.window_hints import WindowHints
from punt_lux.display.theme.float_border import FloatBorder
from punt_lux.display.title_bar_slots import TitleBarSlots
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model import SceneMessage, TextElement
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId
from tests.display.imgui_doubles import FloatBorderCalls
from tests.geometry_doubles import fake_imgui_internal

if TYPE_CHECKING:
    import pytest

_DEFAULT_SIZE = (800.0, 600.0)
_PLACEMENT = WindowPlacement(
    placements={},
    free=FreeWindow(_DEFAULT_SIZE, Rect(0.0, 0.0, 0.0, 0.0), ContentFits()),
    frames=(),
)

# Matches _FakeImgui's window: pos (100, 100), size (400, 300). With a close
# button and a dash to its right, the disc is [(439.5, 104.5), (454.5, 119.5)].
_ON_BUTTON = (446.0, 110.0)
_OFF_BUTTON = (0.0, 0.0)
_EXPECTED_ANCHOR = (439.5, 104.5)


def _make_server() -> RenderLoop:
    """Return a render loop whose layout already places the frame ``_frame`` builds."""
    server = RenderLoop("/tmp/test-lux-frame-info-button.sock")
    frame = _frame()
    server._tiles._layout.sync(
        [HubScopedKey(frame.hub, frame.frame_id)], Rect(0.0, 0.0, 1000.0, 800.0)
    )
    return server


def _frame() -> Frame:
    return Frame(
        hub=HubId.stub(),
        frame_id="f1",
        title="F",
        owner_fds=set(),
        scenes={},
        scene_order=[],
        generation=FrameGeneration.never_shown(),
    )


def _adopt_owner_facts(
    server: RenderLoop, rows: tuple[tuple[str, str], ...] | None
) -> None:
    """Seed the server's owner-facts store for frame ``f1`` via the real push path.

    The store lives on ``SceneReplica``, keyed by ``(hub, frame_id)`` -- not
    on ``Frame`` -- so a test that wants the button to find rows pushes a
    scene naming ``f1`` with ``frame_owner_facts``, exactly as a real Hub
    replication would.
    """
    server._scenes.handle_framed_scene(
        SceneMessage(
            id="s1",
            elements=[TextElement(id="t1", content="Hi")],
            frame_id="f1",
            frame_owner_facts=rows,
        ),
        owner_fd=1,
    )


class _Vec2:
    __slots__ = ("x", "y")

    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y


class _DrawList:
    """Record what was painted, so a test can assert the geometry."""

    rects: list[tuple[float, float, float, float]]
    texts: list[tuple[float, float, str]]
    __slots__ = ("rects", "texts")

    def add_line(self, *_args: object, **_kwargs: object) -> None:
        """Accept the title rule, which this double does not record."""

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.rects = []
        self.texts = []
        return self

    def add_rect_filled(
        self, p_min: _Vec2, p_max: _Vec2, _col: int, _rounding: float = 0.0
    ) -> None:
        self.rects.append((p_min.x, p_min.y, p_max.x, p_max.y))

    def add_text(self, pos: _Vec2, _col: int, text: str) -> None:
        self.texts.append((pos.x, pos.y, text))

    def push_clip_rect(
        self, _low: _Vec2, _high: _Vec2, *, intersect_with_current_clip_rect: bool
    ) -> None: ...

    def pop_clip_rect(self) -> None: ...


class _Colors:
    button = "button"
    button_hovered = "button_hovered"
    text = "text"
    border = SimpleNamespace(value=5)


class _Buttons:
    left = SimpleNamespace(value=0)


class _Style:
    frame_padding = SimpleNamespace(x=4.0)
    item_inner_spacing = SimpleNamespace(x=4.0)
    window_title_align = SimpleNamespace(x=0.5)

    @staticmethod
    def color_(name: str) -> str:
        return name


class _FakeImgui(FloatBorderCalls):
    """A minimal ImGui stand-in scripting ``begin`` plus the button surface."""

    StyleVar_ = SimpleNamespace(
        window_border_size=SimpleNamespace(value=1),
        window_padding=SimpleNamespace(value=2),
        frame_padding=SimpleNamespace(value=3),
        item_spacing=SimpleNamespace(value=4),
    )
    Cond_ = SimpleNamespace(
        always=SimpleNamespace(value=0), first_use_ever=SimpleNamespace(value=0)
    )
    HoveredFlags_ = SimpleNamespace(
        root_and_child_windows=SimpleNamespace(value=0),
        allow_when_blocked_by_popup=SimpleNamespace(value=0),
        allow_when_blocked_by_active_item=SimpleNamespace(value=0),
    )
    WindowFlags_ = SimpleNamespace(
        no_title_bar=SimpleNamespace(value=1), no_collapse=SimpleNamespace(value=32)
    )
    Col_ = _Colors
    MouseButton_ = _Buttons
    internal = fake_imgui_internal()

    _expanded: bool
    _clicked: bool
    _mouse: _Vec2
    _drag: tuple[float, float]  # farthest the press travelled from where it began
    _occluded: bool  # another window is in front of this one, under the mouse
    draw: _DrawList
    __slots__ = ("_clicked", "_drag", "_expanded", "_mouse", "_occluded", "draw")

    def __new__(
        cls,
        *,
        expanded: bool,
        clicked: bool,
        mouse: tuple[float, float] = _OFF_BUTTON,
        drag: tuple[float, float] = (0.0, 0.0),
        occluded: bool = False,
    ) -> Self:
        self = super().__new__(cls)
        self._expanded = expanded
        self._clicked = clicked
        self._mouse = _Vec2(*mouse)
        self._drag = drag
        self._occluded = occluded
        self.draw = _DrawList()
        return self

    def set_next_window_pos(self, _pos: object, _cond: int) -> None: ...

    def set_next_window_size(self, _size: object, _cond: int) -> None: ...

    def set_next_window_size_constraints(self, _min: object, _max: object) -> None: ...

    def begin(self, _title: str, still_open: bool, _flags: int) -> tuple[bool, bool]:
        return self._expanded, still_open

    def is_window_hovered(self, _flags: int) -> bool:
        return not self._occluded

    @staticmethod
    def get_current_context() -> SimpleNamespace:
        return SimpleNamespace(hovered_window=None, nav_window=None, active_id=0)

    def set_window_collapsed(self, _collapsed: bool) -> None: ...

    def end(self) -> None: ...

    def get_window_pos(self) -> _Vec2:
        return _Vec2(100.0, 100.0)

    def get_window_size(self) -> _Vec2:
        return _Vec2(400.0, 300.0)

    def get_frame_height(self) -> float:
        return 20.0

    def get_window_draw_list(self) -> _DrawList:
        return self.draw

    def get_style(self) -> type[_Style]:
        return _Style

    def get_color_u32(self, name: str) -> int:
        return hash(name)

    def calc_text_size(
        self, text: str, *, hide_text_after_double_hash: bool = False
    ) -> _Vec2:
        shown = text.split("##", 1)[0] if hide_text_after_double_hash else text
        return _Vec2(len(shown) * 7.0, 13.0)

    @staticmethod
    def get_font_size() -> float:
        return 14.0

    @staticmethod
    def push_item_width(_width: float) -> None:
        """Accept the item width a content-fit frame fixes."""

    @staticmethod
    def pop_item_width() -> None:
        """Accept the matching pop."""

    def get_mouse_pos(self) -> _Vec2:
        return self._mouse

    def is_mouse_clicked(self, _button: SimpleNamespace) -> bool:
        return self._clicked

    def is_mouse_released(self, _button: SimpleNamespace) -> bool:
        return self._clicked

    def get_io(self) -> SimpleNamespace:
        dx, dy = self._drag
        return SimpleNamespace(
            mouse_drag_threshold=6.0,
            mouse_drag_max_distance_sqr=[dx * dx + dy * dy, 0.0, 0.0, 0.0, 0.0],
        )


def _record_frame_no_op(_self: object, _frame_id: str) -> None:
    """Stand in for ``GeometryCapture.record_frame`` -- see ``_no_op_geometry``."""


def _no_controls(*_args: object, **_kwargs: object) -> str:
    """Stand in for the frame's buttons: these tests exercise the disc."""
    return "none"


def _no_op_geometry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stub the real-imgui geometry recording every render pass makes.

    ``GeometryCapture.record_frame`` reads the live ``imgui_bundle`` module
    directly rather than the injected fake, so it segfaults outside a real
    GL context -- irrelevant to what these tests exercise (the button).
    """
    monkeypatch.setattr(GeometryCapture, "record_frame", _record_frame_no_op)
    monkeypatch.setattr(FrameControls, "paint", _no_controls)


def test_the_button_is_drawn_on_an_expanded_frame(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_op_geometry(monkeypatch)
    server = _make_server()
    fake = _FakeImgui(expanded=True, clicked=False)

    server._painter.paint(_frame(), fake, _PLACEMENT)

    assert fake.draw.rects  # the glyph's background was painted
    assert fake.draw.texts  # and its label


def test_the_disc_is_painted_where_the_title_floor_reserves_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_op_geometry(monkeypatch)
    server = _make_server()
    fake = _FakeImgui(expanded=True, clicked=False)
    window_right = fake.get_window_pos().x + fake.get_window_size().x
    band = FloatBorder.title_band()

    server._painter.paint(_frame(), fake, _PLACEMENT)

    low_x = fake.draw.rects[0][0]
    slots = TitleBarSlots.of(_frame())
    assert low_x == window_right - slots.reserved_width(band)


def test_the_button_is_not_drawn_on_a_collapsed_frame(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_op_geometry(monkeypatch)
    server = _make_server()
    fake = _FakeImgui(expanded=False, clicked=False)

    server._painter.paint(_frame(), fake, _PLACEMENT)

    assert not fake.draw.texts  # collapsed -- no contents, no disc label


def test_clicking_the_button_opens_the_popup_at_the_anchor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_op_geometry(monkeypatch)
    server = _make_server()
    rows = (("Client", "lux"),)
    _adopt_owner_facts(server, rows)
    fake = _FakeImgui(expanded=True, clicked=True, mouse=_ON_BUTTON)

    server._painter.paint(_frame(), fake, _PLACEMENT)

    assert server._frame_info_button.popup.is_open
    assert server._frame_info_button.popup.spawn_pos == _EXPECTED_ANCHOR


def test_a_drag_that_ends_on_the_button_does_not_open_the_popup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A press that moved the frame is a window move, not a click on the glyph."""
    _no_op_geometry(monkeypatch)
    server = _make_server()
    fake = _FakeImgui(expanded=True, clicked=True, mouse=_ON_BUTTON, drag=(40.0, 12.0))

    server._painter.paint(_frame(), fake, _PLACEMENT)

    assert not server._frame_info_button.popup.is_open


def test_a_click_off_the_button_does_not_open_the_popup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_op_geometry(monkeypatch)
    server = _make_server()
    fake = _FakeImgui(expanded=True, clicked=True, mouse=_OFF_BUTTON)

    server._painter.paint(_frame(), fake, _PLACEMENT)

    assert not server._frame_info_button.popup.is_open


def test_a_frame_with_no_owner_facts_still_opens_an_explanatory_popup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An untracked/unresolved owner is never a silent no-op: the popup opens
    with an explicit row rather than staying blank."""
    _no_op_geometry(monkeypatch)
    server = _make_server()
    fake = _FakeImgui(expanded=True, clicked=True, mouse=_ON_BUTTON)

    server._painter.paint(_frame(), fake, _PLACEMENT)

    assert server._frame_info_button.popup.is_open
    assert server._frame_info_button.popup.rows == (("Owner", "unknown"),)


def test_a_resolved_but_empty_result_is_not_treated_as_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A genuinely resolved, empty row set is distinct from an untracked owner --
    only ``None`` (never adopted) gets the explanatory row."""
    _no_op_geometry(monkeypatch)
    server = _make_server()
    _adopt_owner_facts(server, ())
    fake = _FakeImgui(expanded=True, clicked=True, mouse=_ON_BUTTON)

    server._painter.paint(_frame(), fake, _PLACEMENT)

    assert server._frame_info_button.popup.rows == ()


def test_a_click_on_the_button_of_an_occluded_frame_does_not_open_the_popup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The mouse is over the glyph's rect, but another window is in front."""
    _no_op_geometry(monkeypatch)
    server = _make_server()
    fake = _FakeImgui(expanded=True, clicked=True, mouse=_ON_BUTTON, occluded=True)

    server._painter.paint(_frame(), fake, _PLACEMENT)

    assert not server._frame_info_button.popup.is_open


def test_a_frame_without_a_title_bar_draws_no_glyph(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_op_geometry(monkeypatch)
    server = _make_server()
    fake = _FakeImgui(expanded=True, clicked=False)
    frame = _frame()
    frame.hints = WindowHints(flags={"no_title_bar": True})

    server._painter.paint(frame, fake, _PLACEMENT)

    # The float's shadow is all large rects; the glyph's disc would be a small one.
    assert not [r for r in fake.draw.rects if r[2] - r[0] < 50.0]
    assert not fake.draw.texts


def test_a_click_where_a_title_barless_frames_glyph_would_be_opens_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _no_op_geometry(monkeypatch)
    server = _make_server()
    fake = _FakeImgui(expanded=True, clicked=True, mouse=_ON_BUTTON)
    frame = _frame()
    frame.hints = WindowHints(flags={"no_title_bar": True})

    server._painter.paint(frame, fake, _PLACEMENT)

    assert not server._frame_info_button.popup.is_open
