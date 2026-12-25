"""An imgui double with deterministic font and style metrics."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

if TYPE_CHECKING:
    import pytest

__all__ = [
    "CHAR_PX",
    "FONT_PX",
    "FRAME_PAD",
    "INNER_SPACING",
    "WINDOW_BORDER",
    "imgui_with_metrics",
    "install_imgui_metrics",
]

CHAR_PX = 8.0
FONT_PX = 14.0
FRAME_PAD = 4.0
INNER_SPACING = 4.0
WINDOW_BORDER = 1.0

_IMGUI_USERS = (
    "punt_lux.display.renderers.imgui.dialog.imgui",
    "punt_lux.display.renderers.imgui.modal.imgui",
    "punt_lux.display.renderers.imgui.title_bar_width.imgui",
)


def _measure(
    text: str,
    text_end: str | None = None,
    hide_text_after_double_hash: bool = False,
) -> SimpleNamespace:
    """Return the fixed-pitch size of ``text`` as ImGui would measure it."""
    del text_end
    shown = text.split("##", 1)[0] if hide_text_after_double_hash else text
    return SimpleNamespace(x=CHAR_PX * len(shown), y=FONT_PX)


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
        window_border_size=WINDOW_BORDER,
    )
    return imgui


def install_imgui_metrics(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Install one metrics double as ``imgui`` in every dialog-path module."""
    imgui = imgui_with_metrics()
    for target in _IMGUI_USERS:
        monkeypatch.setattr(target, imgui, raising=False)
    return imgui
