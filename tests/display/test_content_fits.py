"""``ContentFits`` -- the Display's per-frame record of following its content."""

from __future__ import annotations

from types import SimpleNamespace

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.replica.frame import Frame
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.identity import HubId


def _frame(frame_id: str = "f1", initial_size: tuple[int, int] | None = None) -> Frame:
    return Frame(
        hub=HubId.stub(),
        frame_id=frame_id,
        title="F",
        owner_fds=set(),
        scenes={},
        scene_order=[],
        initial_size=initial_size,
        generation=FrameGeneration.never_shown(),
    )


def _corner_id(_window: object, _corner: int) -> int:
    return 1


def _idle_imgui() -> SimpleNamespace:
    """An ImGui stand-in with no item active, so no corner grip is held."""
    return SimpleNamespace(
        get_current_context=lambda: SimpleNamespace(active_id=0),
        internal=SimpleNamespace(get_window_resize_corner_id=_corner_id),
    )


def _window(height: float) -> SimpleNamespace:
    return SimpleNamespace(
        content_size=SimpleNamespace(x=0.0, y=height),
        resize_border_held=-1,
        auto_fit_only_grows=True,
        scrollbar_y=False,
        auto_fit_frames_y=0,
    )


def test_a_content_fit_frame_asks_imgui_to_refit_on_a_new_height() -> None:
    window = _window(120.0)

    ContentFits().follow(_frame(), window, _idle_imgui())

    assert window.auto_fit_frames_y == 2


def test_a_frame_with_a_declared_size_is_left_alone() -> None:
    window = _window(120.0)

    ContentFits().follow(_frame(initial_size=(300, 200)), window, _idle_imgui())

    assert window.auto_fit_frames_y == 0


def test_a_frame_that_went_away_is_forgotten() -> None:
    fits = ContentFits()
    fits.follow(_frame("gone"), _window(120.0), _idle_imgui())
    fits.keep_only(["other"])

    window = _window(120.0)
    fits.follow(_frame("gone"), window, _idle_imgui())

    assert window.auto_fit_frames_y == 2
