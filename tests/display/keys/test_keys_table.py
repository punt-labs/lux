"""KeysTable: paints the key listing as two columns, grouped and spaced."""

from __future__ import annotations

from punt_lux.display.keys.chord import Platform
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.keys.key_listing import KeyGroupRows
from punt_lux.display.keys.keys_table import KeysTable
from tests.menu_doubles import FakeImGui


def _listing() -> tuple[KeyGroupRows, ...]:
    return KeyLayout.defaults(Platform.OTHER).listing()


def test_it_paints_every_group_heading_label_and_chord() -> None:
    imgui = FakeImGui()
    KeysTable(_listing()).paint(imgui)
    cells = [cell for row in imgui.table_rows for cell in row]
    for group in _listing():
        assert group.title in cells
        for entry in group.entries:
            assert entry.label in cells
            assert entry.chord in cells


def test_groups_are_set_apart_by_half_a_line_after_the_first() -> None:
    imgui = FakeImGui()
    KeysTable(_listing()).paint(imgui)
    half_line = imgui.get_text_line_height() / 2
    assert imgui.table_gaps == [half_line] * (len(_listing()) - 1)


def test_the_chord_column_starts_two_characters_after_the_longest_label() -> None:
    imgui = FakeImGui()
    KeysTable(_listing()).paint(imgui)
    longest = max(
        imgui.calc_text_size(entry.label).x
        for group in _listing()
        for entry in group.entries
    )
    assert imgui.column_widths[0] == longest + 2 * imgui.calc_text_size("M").x
