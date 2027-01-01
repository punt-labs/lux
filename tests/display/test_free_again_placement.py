"""WindowPlacement: a frame freed again fits its content, not the tile it left."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest

from punt_lux.display.frame_presentation import FramePresentation
from punt_lux.display.free_window import FreeWindow
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from tests.geometry_doubles import no_window

if TYPE_CHECKING:
    from punt_lux.display.content_fits import ContentFits
    from punt_lux.display.replica import Frame

_HUB = HubId.stub()
_KEY = HubScopedKey(_HUB, "f1")
_ALWAYS = 1
_FIRST_USE_EVER = 4


class _Imgui:
    """A scripted ImGui that records the placement and size calls."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, object, object]] = []
        self.window = SimpleNamespace()
        self.Cond_ = SimpleNamespace(
            always=SimpleNamespace(value=_ALWAYS),
            first_use_ever=SimpleNamespace(value=_FIRST_USE_EVER),
        )
        self.internal = SimpleNamespace(
            get_current_window=lambda: self.window,
            find_window_by_name=no_window,
        )

    def get_frame_height(self) -> float:
        """Return a title-bar height."""
        return 19.0

    def set_next_window_pos(self, pos: object, cond: object) -> None:
        """Record the position asked for."""
        self.calls.append(("pos", pos, cond))

    def set_next_window_size(self, size: object, cond: object) -> None:
        """Record the size asked for."""
        self.calls.append(("size", size, cond))

    def set_next_window_size_constraints(self, low: object, high: object) -> None:
        """Accept the content-fit bounds."""


class _NoFits:
    """A ContentFits stand-in, in whose font every size was taken or none was."""

    def __init__(self, *, is_outdated: bool = False) -> None:
        self.begun_again = 0
        self._is_outdated = is_outdated

    def is_outdated(self, frame: object) -> bool:
        """Return what this was made with."""
        return self._is_outdated

    @property
    def is_font_new(self) -> bool:
        """Return that the font is the one of the last pass."""
        return False

    def begin_again(self, frame: object) -> None:
        """Count the call."""
        self.begun_again += 1

    def follow(self, frame: object, window: object, imgui: object) -> None:
        """Do nothing."""


def _content_fit_frame() -> Frame:
    stand_in = SimpleNamespace(
        hub=_HUB,
        frame_id="f1",
        key=_KEY,
        cascade_index=0,
        scenes={},
        hints=SimpleNamespace(
            initial_size=None, flags={"no_title_bar": True}, layout="rows"
        ),
    )
    return cast("Frame", stand_in)


def _placement(mode: Mode, fits: _NoFits | None = None) -> WindowPlacement:
    return WindowPlacement.for_pass(
        free=FreeWindow.within(
            SimpleNamespace(x=2000.0, y=1000.0),
            Rect(0.0, 0.0, 0.0, 0.0),
            cast("ContentFits", fits or _NoFits()),
        ),
        placements={_KEY: Placement(mode, Rect(0, 0, 0, 0))},
        frames=(),
    )


def test_a_frame_freed_again_opens_small_so_it_fits_its_content_not_the_old_tile() -> (
    None
):
    imgui = _Imgui()
    _placement(Mode.FREE_AGAIN).place(_content_fit_frame(), cast("Any", imgui), "f1")
    assert ("size", (1.0, 1.0), _ALWAYS) in imgui.calls


def test_a_frame_freed_again_is_asked_to_fit_unseen_once_begun() -> None:
    imgui = _Imgui()
    _placement(Mode.FREE_AGAIN).keep_fitted(_content_fit_frame(), cast("Any", imgui))
    assert vars(imgui.window) == {
        "auto_fit_frames_x": 1,
        "auto_fit_frames_y": 1,
        "auto_fit_only_grows": False,
        "hidden": True,
    }


@pytest.mark.parametrize(
    ("mode", "position_cond"),
    [
        (Mode.FREE, _FIRST_USE_EVER),
        (Mode.FLOATING, _FIRST_USE_EVER),
        (Mode.RETURNING, _ALWAYS),
    ],
)
def test_a_frame_sized_in_another_font_opens_anew_where_it_is(
    mode: Mode, position_cond: int
) -> None:
    imgui, fits = _Imgui(), _NoFits(is_outdated=True)
    placement = _placement(mode, fits)
    placement.place(_content_fit_frame(), cast("Any", imgui), "f1")
    placement.keep_fitted(_content_fit_frame(), cast("Any", imgui))

    sizes = [call for call in imgui.calls if call[0] == "size"]
    assert sizes[-1] == ("size", (1.0, 1.0), _ALWAYS)
    assert [cond for name, _, cond in imgui.calls if name == "pos"] == [position_cond]
    assert imgui.window.hidden
    assert fits.begun_again == 1


def test_a_tile_sized_in_another_font_keeps_its_rect_and_waits() -> None:
    imgui, fits = _Imgui(), _NoFits(is_outdated=True)
    placement = _placement(Mode.TILED, fits)
    placement.place(_content_fit_frame(), cast("Any", imgui), "f1")
    placement.keep_fitted(_content_fit_frame(), cast("Any", imgui))

    assert ("size", (1.0, 1.0), _ALWAYS) not in imgui.calls
    assert vars(imgui.window) == {}
    assert fits.begun_again == 0


def test_a_frame_placed_free_for_the_first_time_is_left_to_imgui() -> None:
    imgui = _Imgui()
    placement = _placement(Mode.FREE)
    placement.place(_content_fit_frame(), cast("Any", imgui), "f1")
    placement.keep_fitted(_content_fit_frame(), cast("Any", imgui))
    assert ("size", (0.0, 0.0), _FIRST_USE_EVER) in imgui.calls
    assert vars(imgui.window) == {}


@pytest.mark.parametrize("mode", [Mode.TILED, Mode.FREE])
def test_a_frame_that_is_not_freed_again_is_not_measured_each_pass(
    mode: Mode, monkeypatch: pytest.MonkeyPatch
) -> None:
    measured: list[Frame] = []

    def initial_size(frame: Frame, imgui: object) -> tuple[float, float]:
        measured.append(frame)
        return (0.0, 0.0)

    monkeypatch.setattr(FramePresentation, "initial_size", initial_size)
    _placement(mode).keep_fitted(_content_fit_frame(), cast("Any", _Imgui()))
    assert measured == []
