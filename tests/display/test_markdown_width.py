"""A markdown block asks an auto-fitting frame for a readable line width."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from punt_lux.display import live_context, markdown_width
from punt_lux.display.markdown_width import MarkdownWidth

if TYPE_CHECKING:
    import pytest

_FONT_SIZE = 17.6


def _imgui(*, fitting_frames: int, flags: int = 0) -> MagicMock:
    fake = MagicMock()
    fake.get_font_size.return_value = _FONT_SIZE
    window = fake.get_current_context.return_value.current_window
    window.auto_fit_frames_x = fitting_frames
    window.flags = flags
    fake.WindowFlags_.always_auto_resize.value = 1 << 6
    return fake


def _install(monkeypatch: pytest.MonkeyPatch, fake: MagicMock) -> None:
    monkeypatch.setattr(live_context, "imgui", fake)
    monkeypatch.setattr(markdown_width, "imgui", fake)


def test_a_window_still_fitting_its_content_gets_a_reserved_line_width(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _imgui(fitting_frames=2)
    _install(monkeypatch, fake)
    MarkdownWidth().reserve()
    ((size,), _) = fake.dummy.call_args
    assert (size.x, size.y) == (_FONT_SIZE * MarkdownWidth.PREFERRED_EMS, 0.0)


def test_an_always_auto_resize_window_gets_it_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _imgui(fitting_frames=0, flags=1 << 6)
    _install(monkeypatch, fake)
    MarkdownWidth().reserve()
    assert fake.dummy.call_count == 1


def test_a_window_the_user_sized_gets_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _imgui(fitting_frames=0)
    _install(monkeypatch, fake)
    MarkdownWidth().reserve()
    assert fake.dummy.call_count == 0
