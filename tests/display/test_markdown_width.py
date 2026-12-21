"""A markdown block asks an auto-fitting frame for a readable line width."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from punt_lux.display import live_context, markdown_width
from punt_lux.display.markdown_width import MarkdownWidth

_FONT_SIZE = 17.6
_PAGE = "A paragraph of prose that runs on well past the width of a short note, " * 3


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
    MarkdownWidth(_PAGE).reserve()
    ((size,), _) = fake.dummy.call_args
    assert size.x == pytest.approx(_FONT_SIZE * MarkdownWidth.PREFERRED_EMS)
    assert size.y == 0.0


def test_an_always_auto_resize_window_gets_it_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _imgui(fitting_frames=0, flags=1 << 6)
    _install(monkeypatch, fake)
    MarkdownWidth(_PAGE).reserve()
    assert fake.dummy.call_count == 1


def test_a_window_the_user_sized_gets_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _imgui(fitting_frames=0)
    _install(monkeypatch, fake)
    MarkdownWidth(_PAGE).reserve()
    assert fake.dummy.call_count == 0


def test_a_note_of_short_lines_asks_for_less_than_a_page() -> None:
    assert (
        MarkdownWidth("Two short lines.\nStill short.").ems
        == MarkdownWidth.NOTE_MIN_EMS
    )


def test_a_table_or_code_block_asks_for_the_whole_page() -> None:
    assert MarkdownWidth("| a | b |\n|---|---|").ems == MarkdownWidth.PREFERRED_EMS
    assert MarkdownWidth("```py\nx = 1\n```").ems == MarkdownWidth.PREFERRED_EMS


def test_long_prose_asks_for_the_whole_page() -> None:
    assert MarkdownWidth(_PAGE).ems == MarkdownWidth.PREFERRED_EMS


def test_a_line_between_note_and_page_asks_in_proportion() -> None:
    ems = MarkdownWidth("x" * 60).ems
    assert MarkdownWidth.NOTE_MIN_EMS < ems < MarkdownWidth.PREFERRED_EMS
