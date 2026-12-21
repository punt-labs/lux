"""A markdown block asks an auto-fitting frame for a readable line width."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from punt_lux.display import live_context, markdown_width
from punt_lux.display.markdown_extent import MarkdownExtent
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


def test_a_note_of_short_lines_asks_for_the_least() -> None:
    ems = MarkdownWidth("Hi.").ems
    assert ems == MarkdownWidth.NOTE_MIN_EMS
    assert ems < MarkdownWidth("Two.\nShort.").ems


def test_a_small_table_asks_for_its_columns_not_a_page() -> None:
    ems = MarkdownWidth("| name | age |\n|---|---:|\n| Ada | 36 |\n").ems
    assert ems < MarkdownWidth.PREFERRED_EMS / 2


def test_a_small_csv_block_asks_for_its_columns_not_a_page() -> None:
    ems = MarkdownWidth("```csv\nname,age\nAda,36\n```").ems
    assert ems < MarkdownWidth.PREFERRED_EMS / 2


def test_a_table_with_wide_cells_asks_for_more() -> None:
    narrow = MarkdownWidth("| a | b |\n|---|---|\n| x | y |\n").ems
    wide = MarkdownWidth("| a | b |\n|---|---|\n| " + "x" * 30 + " | y |\n").ems
    assert wide > narrow


def test_a_short_code_block_asks_for_its_longest_line_and_a_gutter() -> None:
    ems = MarkdownWidth("```py\nx = 1\nreturn 3.14159 * r * r\n```").ems
    assert MarkdownWidth.NOTE_MIN_EMS < ems < MarkdownWidth.PREFERRED_EMS / 2


def test_long_prose_asks_for_the_whole_page() -> None:
    assert MarkdownWidth(_PAGE).ems == MarkdownWidth.PREFERRED_EMS


def test_lines_of_one_paragraph_run_together() -> None:
    assert MarkdownWidth("x" * 30 + "\n" + "x" * 30).ems > MarkdownWidth("x" * 30).ems


def test_a_line_between_note_and_page_asks_in_proportion() -> None:
    ems = MarkdownWidth("x" * 60).ems
    assert MarkdownWidth.NOTE_MIN_EMS < ems < MarkdownWidth.PREFERRED_EMS


def test_a_document_keeps_its_document_width() -> None:
    assert MarkdownWidth("x", has_contents=True).ems == MarkdownWidth.DOCUMENT_EMS


def test_link_targets_and_markup_take_no_width() -> None:
    plain = MarkdownWidth("see the docs and Alias bold x here and more words")
    marked = MarkdownWidth(
        "see [the docs](https://example.com/a/very/long/path/to/page) and "
        "![[note|Alias]] **bold** `x` <b>here</b> and more words"
    )
    assert marked.ems == plain.ems


_SAME_DATA = (
    "## Same data\n\nPipe:\n\n| name | age | city |\n|---|---:|---|\n"
    "| Smith, John | 41 | Leeds |\n| Ada | 36 | London |\n\n"
    'CSV:\n\n```csv\nname,age,city\n"Smith, John",41,Leeds\nAda,36,London\n```\n'
)


def test_a_table_is_reserved_room_for_its_widest_cells_on_one_line() -> None:
    # Smith, John (11), age (3) and London (6) characters, as a column each.
    needed = MarkdownExtent.columns_ems([11, 3, 6])
    assert MarkdownWidth(_SAME_DATA).ems >= needed


def test_the_pipe_table_and_the_csv_table_ask_for_the_same_width() -> None:
    pipe = _SAME_DATA.split("CSV:")[0]
    csv_table = '```csv\nname,age,city\n"Smith, John",41,Leeds\nAda,36,London\n```\n'
    assert MarkdownWidth(pipe).ems == MarkdownWidth(csv_table).ems
