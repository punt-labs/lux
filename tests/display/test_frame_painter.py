"""FramePainter paints a frame's window: its name, body and chip, in that order."""

from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace
from typing import Any, ClassVar, cast

import pytest

from punt_lux.display.frame_controls import FrameControls
from punt_lux.display.frame_painter import FramePainter
from punt_lux.display.frame_presentation import FramePresentation, Gesture


class _Placement:
    """Scripted placement: what begin reports, and what the chip answers."""

    def __init__(
        self, order: list[str], *, expanded: bool, chip: Gesture, open_: bool = True
    ) -> None:
        self._order = order
        self._expanded = expanded
        self._chip: Gesture = chip
        self._open = open_
        self.names: list[str] = []

    def begin(self, *_args: object, **_kwargs: object) -> tuple[bool, bool]:
        return self._expanded, self._open

    def keep_fitted(self, *_args: object) -> None:
        return None

    def has_title_bar(self, _frame: object) -> bool:
        return False

    def item_width(self, *_args: object) -> Any:
        return nullcontext()

    def content_clip(self, *_args: object) -> Any:
        return nullcontext()

    def paint_name(self, _frame: object, _imgui: object, title: str) -> None:
        self._order.append("name")
        self.names.append(title)

    @property
    def theme(self) -> None:
        return None

    def controls(self, *_args: object, **_kwargs: object) -> Gesture:
        self._order.append("chip")
        return self._chip


class _Imgui:
    HoveredFlags_ = SimpleNamespace(root_and_child_windows=SimpleNamespace(value=1))

    def __init__(self, order: list[str]) -> None:
        self._order = order

    def is_window_hovered(self, _flags: int) -> bool:
        return True

    def is_window_docked(self) -> bool:
        return False

    def get_mouse_pos(self) -> Any:
        return SimpleNamespace(x=30.0, y=40.0)

    def end(self) -> None:
        self._order.append("end")


class _Recorder:
    """Records what the painter hands its collaborators, in one shared order."""

    def __init__(self, order: list[str]) -> None:
        self.order = order
        self.opened: list[tuple[object, tuple[float, float]]] = []
        self.recorded: list[str] = []

    def frame_window_label(self, _frame: object) -> str:
        return "notes #\u200b#\u200b draft##f1"

    def frame_title(self, _frame: object) -> str:
        return "notes ## draft"

    def painted(self, *_args: object, **_kwargs: object) -> None:
        return None

    def render(self, *_args: object) -> None:
        self.order.append("body")

    def open(self, frame: object, at: tuple[float, float]) -> None:
        self.opened.append((frame, at))

    def record_frame(self, frame_id: str) -> None:
        self.recorded.append(frame_id)


class _EndButton:
    offered = False

    def __init__(self, order: list[str]) -> None:
        self._order = order

    def painted(self) -> None:
        self._order.append("painted")


class _Rig:
    """A painter over recording doubles, and the order things happened in."""

    current: ClassVar[_Rig]  # the rig whose scripted buttons answer

    def __init__(
        self, *, expanded: bool = True, chip: Gesture = "none", open_: bool = True
    ) -> None:
        _Rig.current = self
        self.order: list[str] = []
        self.rec = _Recorder(self.order)
        self.placement = _Placement(
            self.order, expanded=expanded, chip=chip, open_=open_
        )
        self.imgui = _Imgui(self.order)
        self.frame = SimpleNamespace(frame_id="f1", end_button=_EndButton(self.order))
        double = cast("Any", self.rec)
        self.painter = FramePainter(
            addressing=double,
            tiles=double,
            body=double,
            info=double,
            geometry=double,
        )

    def paint(self) -> tuple[Gesture, bool]:
        return self.painter.paint(
            cast("Any", self.frame), self.imgui, cast("Any", self.placement)
        )


def _no_flags(*_args: object) -> int:
    return 0


@pytest.fixture(autouse=True)
def _flags(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(FramePresentation, "flags", staticmethod(_no_flags))


@pytest.fixture(autouse=True)
def _controls(monkeypatch: pytest.MonkeyPatch) -> None:
    """Answer for the frame's buttons with what the placement double scripts."""

    def paint(controls: FrameControls, *_args: object, **_kwargs: object) -> Gesture:
        return _Rig.current.placement.controls()

    monkeypatch.setattr(FrameControls, "paint", paint)


def test_the_body_comes_first_then_the_name_then_the_chip() -> None:
    rig = _Rig()
    assert rig.paint() == ("none", True)
    assert rig.order == ["painted", "body", "name", "chip", "end"]


def test_the_name_painted_is_the_title_as_typed() -> None:
    rig = _Rig()
    rig.paint()
    assert rig.placement.names == ["notes ## draft"]  # the title, not the label


def test_the_rect_is_recorded_after_the_contents_and_before_the_window_ends() -> None:
    rig = _Rig()
    rig.paint()
    assert rig.rec.recorded == ["f1"]


def test_the_info_gesture_opens_the_popup_at_the_pointer_and_leaves_the_frame_up() -> (
    None
):
    rig = _Rig(chip="info")
    result, _hovered = rig.paint()
    assert result == "none"
    assert rig.rec.opened == [(rig.frame, (30.0, 40.0))]
    assert rig.rec.recorded == ["f1"]


def test_a_chip_that_docks_the_frame_ends_the_window_without_recording_it() -> None:
    rig = _Rig(chip="minimized")
    result, _hovered = rig.paint()
    assert result == "minimized"
    assert rig.rec.recorded == []
    assert rig.order[-1] == "end"


def test_a_window_gesture_skips_the_name_the_body_and_the_chip() -> None:
    rig = _Rig(open_=False)
    result, _hovered = rig.paint()
    assert result == "ended"
    assert rig.order == ["end"]
    assert rig.rec.recorded == []


def test_a_window_imgui_reports_unexpanded_is_not_docked() -> None:
    rig = _Rig(expanded=False)
    result, _hovered = rig.paint()
    assert result == "none"
    assert "body" not in rig.order
