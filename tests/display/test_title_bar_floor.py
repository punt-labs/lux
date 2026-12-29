"""TitleBarFloor — the narrowest frame width that shows a whole title."""

from __future__ import annotations

import math
from types import SimpleNamespace

from punt_lux.display.replica.frame import Frame
from punt_lux.display.title_bar_floor import TitleBarFloor
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.identity import HubId

_CHAR = 8.0
_PAD = 10.0  # the floating title bar's own room at each end
_INNER = 4.0
_FONT = 14.0
_BAND = 24.0  # a floating frame's title bar
_CAP = 600.0
# Info, dash and close reach 60.5 px in from the right at a 24 px band, plus a
# margin of two inner spacings.
_RESERVED = 60.5 + 8.0
# Two blanks hold the 6 px dot and the gap after it.
_DOT_ROOM = 2 * _CHAR


class _Imgui:
    """Fixed-pitch metrics: 8 px a character, ``align`` the title alignment."""

    __slots__ = ("_align",)

    def __init__(self, align: float) -> None:
        self._align = align

    def get_style(self) -> SimpleNamespace:
        return SimpleNamespace(
            frame_padding=SimpleNamespace(x=_PAD),
            item_inner_spacing=SimpleNamespace(x=_INNER),
            window_title_align=SimpleNamespace(x=self._align),
        )

    @staticmethod
    def get_font_size() -> float:
        return _FONT

    @staticmethod
    def get_frame_height() -> float:
        return _BAND

    @staticmethod
    def calc_text_size(
        text: str, *, hide_text_after_double_hash: bool = False
    ) -> SimpleNamespace:
        shown = text.split("##", 1)[0] if hide_text_after_double_hash else text
        return SimpleNamespace(x=_CHAR * len(shown), y=_FONT)


def _frame(*, flags: dict[str, bool] | None = None, closable: bool = True) -> Frame:
    return Frame(
        hub=HubId.stub(),
        frame_id="f1",
        title="Save",
        owner_fds=set(),
        scenes={},
        scene_order=[],
        flags=flags or {},
        end_action="hub_remove" if closable else "none",
        generation=FrameGeneration.never_shown(),
    )


def _width(
    title: str,
    *,
    align: float = 0.0,
    frame: Frame | None = None,
    cap: float = _CAP,
) -> float:
    floor = TitleBarFloor(_Imgui(align))
    return floor.minimum_width(frame or _frame(), title, cap)


def test_a_left_aligned_title_needs_its_text_and_the_buttons() -> None:
    assert _width("Save") == math.ceil(_PAD + _DOT_ROOM + _CHAR * 4 + _RESERVED)


def test_a_frame_with_no_title_bar_needs_no_width() -> None:
    assert _width("Save", frame=_frame(flags={"no_title_bar": True})) == 0.0


def test_a_centered_title_needs_more_room_than_a_left_aligned_one() -> None:
    assert _width("Save", align=0.5) > _width("Save", align=0.0)


def test_a_frame_without_a_close_button_needs_less_width() -> None:
    with_close = _width("Save", align=0.5, frame=_frame(closable=True))
    without_close = _width("Save", align=0.5, frame=_frame(closable=False))

    assert with_close == 167.0
    assert without_close == 149.0


def test_text_after_double_hash_is_not_measured() -> None:
    assert _width("Save##some-long-hidden-suffix") == _width("Save")


def test_a_title_wider_than_the_cap_is_held_at_the_cap() -> None:
    assert _width("x" * 200) == _CAP


def test_a_right_aligned_title_still_has_a_finite_width() -> None:
    assert _width("Save", align=1.0) == _width("Save", align=0.9)
