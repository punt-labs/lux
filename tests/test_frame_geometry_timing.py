"""``_render_single_frame`` records the frame rect at the right moment.

The frame's geometry must be captured AFTER its contents lay out, so an
auto-resized frame records this frame's final rect rather than the previous or
partial size; and a docked-but-collapsed frame — which still paints its tab —
must record too, or a visibly present frame reads as "did not paint".

These assert the call order GL-free: ``imgui`` is a parameter, so a fake stands
in for it, and ``GeometryCapture.record_frame`` and ``_render_frame_contents``
are spied to record when they run. No real ImGui call is made.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Self

from punt_lux.display import RenderLoop
from punt_lux.display.content_fits import ContentFits
from punt_lux.display.frame_body import FrameBody
from punt_lux.display.frame_controls import FrameControls
from punt_lux.display.frame_presentation import FramePresentation
from punt_lux.display.geometry_capture import GeometryCapture
from punt_lux.display.menus.frame_info_button import FrameInfoButton
from punt_lux.display.replica.frame import Frame
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId
from tests.display.imgui_doubles import FloatBorderCalls
from tests.geometry_doubles import fake_imgui_internal

if TYPE_CHECKING:
    import pytest

    from punt_lux.wire.model.frame_ending import EndAction

_DEFAULT_SIZE = (800.0, 600.0)
_PLACEMENT = WindowPlacement(
    placements={}, max_size=_DEFAULT_SIZE, fits=ContentFits(), frames=()
)


def _make_server() -> RenderLoop:
    """Return a render loop whose layout already places the frame ``_frame`` builds."""
    server = RenderLoop("/tmp/test-lux-frame-timing.sock")
    frame = _frame()
    server._tiles._layout.sync(
        [HubScopedKey(frame.hub, frame.frame_id)], Rect(0.0, 0.0, 1000.0, 800.0)
    )
    return server


def _frame(end_action: EndAction = "hub_remove") -> Frame:
    return Frame(
        hub=HubId.stub(),
        frame_id="f1",
        title="F",
        owner_fds=set(),
        scenes={},
        scene_order=[],
        end_action=end_action,
        generation=FrameGeneration.never_shown(),
    )


class _FakeImgui(FloatBorderCalls):
    """A minimal ImGui stand-in scripting ``begin`` and the docked state."""

    Col_ = SimpleNamespace(border=SimpleNamespace(value=5))
    WindowFlags_ = SimpleNamespace(no_collapse=SimpleNamespace(value=32))
    StyleVar_ = SimpleNamespace(
        window_border_size=SimpleNamespace(value=1),
        window_padding=SimpleNamespace(value=2),
        frame_padding=SimpleNamespace(value=3),
        item_spacing=SimpleNamespace(value=4),
    )
    _expanded: bool
    _docked: bool
    _order: list[str]
    _pressed_close: bool
    offered_close: bool | None  # None: no close button was offered
    __slots__ = ("_docked", "_expanded", "_order", "_pressed_close", "offered_close")

    Cond_ = SimpleNamespace(
        always=SimpleNamespace(value=0), first_use_ever=SimpleNamespace(value=0)
    )
    HoveredFlags_ = SimpleNamespace(root_and_child_windows=SimpleNamespace(value=0))
    internal = fake_imgui_internal()

    @staticmethod
    def get_current_context() -> SimpleNamespace:
        return SimpleNamespace(active_id=0)

    def __new__(
        cls,
        *,
        expanded: bool,
        docked: bool,
        order: list[str],
        pressed_close: bool = False,
    ) -> Self:
        self = super().__new__(cls)
        self._expanded = expanded
        self._docked = docked
        self._order = order
        self._pressed_close = pressed_close
        self.offered_close = None
        return self

    def set_next_window_pos(self, _pos: object, _cond: int) -> None: ...

    def set_next_window_size(self, _size: object, _cond: int) -> None: ...

    def set_next_window_size_constraints(self, _min: object, _max: object) -> None: ...

    def get_frame_height(self) -> float:
        return 20.0

    @staticmethod
    def get_font_size() -> float:
        return 14.0

    @staticmethod
    def push_item_width(_width: float) -> None:
        """Accept the item width a content-fit frame fixes."""

    @staticmethod
    def pop_item_width() -> None:
        """Accept the matching pop."""

    @staticmethod
    def get_style() -> SimpleNamespace:
        return SimpleNamespace(
            frame_padding=SimpleNamespace(x=4.0),
            item_inner_spacing=SimpleNamespace(x=4.0),
            window_title_align=SimpleNamespace(x=0.5),
        )

    @staticmethod
    def calc_text_size(
        text: str, *, hide_text_after_double_hash: bool = False
    ) -> SimpleNamespace:
        shown = text.split("##", 1)[0] if hide_text_after_double_hash else text
        return SimpleNamespace(x=8.0 * len(shown), y=14.0)

    def begin(
        self, _title: str, p_open: bool | None, _flags: int
    ) -> tuple[bool, bool | None]:
        # ImGui draws a close button only when given a p_open; pressing it
        # reports False.
        self.offered_close = p_open
        if p_open is None:
            return self._expanded, None
        return self._expanded, not self._pressed_close

    def is_window_hovered(self, _flags: int) -> bool:
        return False

    def is_window_docked(self) -> bool:
        return self._docked

    def end(self) -> None:
        self._order.append("end")


def _spy(monkeypatch: pytest.MonkeyPatch, server: RenderLoop, order: list[str]) -> None:
    """Record when contents render and when the frame rect is captured."""

    def render_contents(*_args: object) -> None:
        order.append("contents")

    def render_info_button(_self: object, *_args: object) -> None:
        """No-op: the button is irrelevant to the capture-order this file proves."""

    def resolve_flags(*_args: object) -> int:
        return 0

    def record_frame(_self: object, _fid: str) -> None:
        order.append("record")

    def paint_controls(*_args: object, **_kwargs: object) -> str:
        return "none"

    monkeypatch.setattr(FrameBody, "render", render_contents)
    monkeypatch.setattr(FrameControls, "paint", paint_controls)
    monkeypatch.setattr(FrameInfoButton, "render", render_info_button)
    monkeypatch.setattr(FramePresentation, "flags", staticmethod(resolve_flags))
    monkeypatch.setattr(GeometryCapture, "record_frame", record_frame)


def test_expanded_frame_records_after_contents_before_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = _make_server()
    order: list[str] = []
    _spy(monkeypatch, server, order)
    fake = _FakeImgui(expanded=True, docked=False, order=order)

    result, _hovered = server._painter.paint(_frame(), fake, _PLACEMENT)

    assert result == "none"
    # The contents lay out first, then the final rect is recorded, then the
    # window closes — recording before contents would capture a stale size.
    assert order == ["contents", "record", "end"]


def test_docked_collapsed_frame_records_before_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = _make_server()
    order: list[str] = []
    _spy(monkeypatch, server, order)
    fake = _FakeImgui(expanded=False, docked=True, order=order)

    result, _hovered = server._painter.paint(_frame(), fake, _PLACEMENT)

    assert result == "none"
    # A docked-but-collapsed frame paints no contents but still records its tab
    # rect before closing.
    assert order == ["record", "end"]


def test_an_endable_frame_is_drawn_with_a_close_button(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = _make_server()
    order: list[str] = []
    _spy(monkeypatch, server, order)
    fake = _FakeImgui(expanded=True, docked=False, order=order)

    server._painter.paint(_frame(), fake, _PLACEMENT)

    assert fake.offered_close is True


def test_a_none_frame_is_drawn_without_a_close_button(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = _make_server()
    order: list[str] = []
    _spy(monkeypatch, server, order)
    fake = _FakeImgui(expanded=True, docked=False, order=order, pressed_close=True)

    result, _hovered = server._painter.paint(_frame("none"), fake, _PLACEMENT)

    assert fake.offered_close is None
    assert result == "none"


def test_pressing_close_reports_ended_and_paints_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = _make_server()
    order: list[str] = []
    _spy(monkeypatch, server, order)
    fake = _FakeImgui(expanded=True, docked=False, order=order, pressed_close=True)

    result, _hovered = server._painter.paint(_frame(), fake, _PLACEMENT)

    assert result == "ended"
    assert order == ["end"]


def test_an_unexpanded_window_is_not_docked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = _make_server()
    order: list[str] = []
    _spy(monkeypatch, server, order)
    fake = _FakeImgui(expanded=False, docked=False, order=order)

    result, _hovered = server._painter.paint(_frame(), fake, _PLACEMENT)

    assert result == "none"
    assert "contents" not in order


def test_a_dock_gesture_is_reported_after_the_contents_painted_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = _make_server()
    order: list[str] = []
    _spy(monkeypatch, server, order)

    def dock(*_args: object, **_kwargs: object) -> str:
        order.append("controls")
        return "minimized"

    monkeypatch.setattr(FrameControls, "paint", dock)
    fake = _FakeImgui(expanded=True, docked=False, order=order)

    result, _hovered = server._painter.paint(_frame(), fake, _PLACEMENT)

    assert result == "minimized"
    assert order.count("contents") == 1
    assert order.index("contents") < order.index("controls")
    assert order[-1] == "end"


def test_a_close_pressed_after_a_replacement_arrived_names_the_drawn_generation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # poll_clients adopts the replacement before this turn reads the click, but the
    # click landed on the window drawn the turn before.
    server = _make_server()
    order: list[str] = []
    _spy(monkeypatch, server, order)
    frame = _frame()
    frame.scenes["s1"] = SceneMessage(id="s1", elements=[], frame_id="f1")
    frame.scene_order = ["s1"]
    drawn = FrameGeneration(boot="b", serial=1)
    replacement = FrameGeneration(boot="b", serial=2)
    frame.end_button.adopt("hub_remove", drawn)
    server._painter.paint(
        frame, _FakeImgui(expanded=True, docked=False, order=order), _PLACEMENT
    )
    frame.end_button.adopt("hub_remove", replacement)

    result, _hovered = server._painter.paint(
        frame,
        _FakeImgui(expanded=True, docked=False, order=order, pressed_close=True),
        _PLACEMENT,
    )

    assert result == "ended"
    assert FrameGeneration.model_validate(frame.end_request().value) == drawn


def test_a_close_pressed_on_a_frame_never_drawn_names_never_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A frame reborn between turns keeps its ImGui window id, so a press ImGui
    # recorded for the old frame is read on the new one before anything was drawn.
    server = _make_server()
    order: list[str] = []
    _spy(monkeypatch, server, order)
    frame = Frame(
        hub=HubId.stub(),
        frame_id="f1",
        title="F",
        owner_fds=set(),
        scenes={"s1": SceneMessage(id="s1", elements=[], frame_id="f1")},
        scene_order=["s1"],
        generation=FrameGeneration(boot="b", serial=2),
    )

    result, _hovered = server._painter.paint(
        frame,
        _FakeImgui(expanded=True, docked=False, order=order, pressed_close=True),
        _PLACEMENT,
    )

    assert result == "ended"
    assert (
        FrameGeneration.model_validate(frame.end_request().value)
        == FrameGeneration.never_shown()
    )
