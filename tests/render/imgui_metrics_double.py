"""An imgui double with deterministic font and style metrics."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

__all__ = [
    "CHAR_PX",
    "FONT_PX",
    "FRAME_PAD",
    "INNER_SPACING",
    "imgui_with_metrics",
]

CHAR_PX = 8.0
FONT_PX = 14.0
FRAME_PAD = 4.0
INNER_SPACING = 4.0


def _measure(text: str) -> SimpleNamespace:
    """Return the fixed-pitch size of ``text``."""
    return SimpleNamespace(x=CHAR_PX * len(text), y=FONT_PX)


def imgui_with_metrics() -> MagicMock:
    """Return an imgui double whose text, font and style measure like numbers."""
    imgui = MagicMock()
    imgui.FLT_MAX = 3.4e38
    imgui.begin_popup_modal.return_value = (False, False)
    imgui.calc_text_size.side_effect = _measure
    imgui.get_font_size.return_value = FONT_PX
    imgui.get_style.return_value = SimpleNamespace(
        frame_padding=SimpleNamespace(x=FRAME_PAD, y=3.0),
        item_inner_spacing=SimpleNamespace(x=INNER_SPACING, y=4.0),
    )
    return imgui
