"""A content-fit frame draws its inputs at one width the fit can count on."""

from __future__ import annotations

from unittest.mock import MagicMock

from punt_lux.display.item_width import ItemWidth
from punt_lux.display.replica import Frame


def _frame(*, fits: bool) -> Frame:
    frame = MagicMock(spec=Frame)
    frame.hints.flags = {} if fits else {"auto_resize": True}
    frame.hints.initial_size = None
    frame.scenes = {}
    return frame


def _imgui() -> MagicMock:
    imgui = MagicMock()
    imgui.get_font_size.return_value = 14.0
    return imgui


def test_a_fitting_frame_pushes_16_ems_and_pops_them() -> None:
    imgui = _imgui()
    with ItemWidth(_frame(fits=True), imgui):
        imgui.push_item_width.assert_called_once_with(14.0 * 16.0)
        imgui.pop_item_width.assert_not_called()
    imgui.pop_item_width.assert_called_once_with()


def test_a_frame_with_its_own_size_leaves_the_width_alone() -> None:
    imgui = _imgui()
    with ItemWidth(_frame(fits=False), imgui):
        pass
    imgui.push_item_width.assert_not_called()
    imgui.pop_item_width.assert_not_called()
