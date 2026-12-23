"""KeysTable -- paints the key listing as two columns, grouped and spaced."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

if TYPE_CHECKING:
    from punt_lux.display.keys.key_listing import KeyGroupRows

__all__ = ["KeysTable"]


@final
class KeysTable:
    """The rows of the Keys panel: a heading per group, a label and a chord per key.

    It paints inside the window the panel opened and knows nothing of opening,
    closing or focus. Groups are set apart by half a line, and the chord column
    starts two character widths after the longest label.

    ``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
    """

    _groups: tuple[KeyGroupRows, ...]
    __slots__ = ("_groups",)

    def __new__(cls, groups: tuple[KeyGroupRows, ...]) -> Self:
        self = super().__new__(cls)
        self._groups = groups
        return self

    def paint(self, imgui: Any) -> None:
        """Draw the listing at the cursor."""
        if not imgui.begin_table("keys_rows", 2):
            return
        try:
            fixed = imgui.TableColumnFlags_.width_fixed.value
            imgui.table_setup_column("Action", fixed, self._label_column(imgui))
            imgui.table_setup_column("Keys", fixed)
            for position, group in enumerate(self._groups):
                if position:
                    self._paint_gap(imgui)
                self._paint_group(imgui, group)
        finally:
            imgui.end_table()

    def _label_column(self, imgui: Any) -> float:
        """Return the longest label's width plus a two-character gutter."""
        longest = max(
            imgui.calc_text_size(entry.label).x
            for group in self._groups
            for entry in group.entries
        )
        return float(longest + 2 * imgui.calc_text_size("M").x)

    @staticmethod
    def _paint_gap(imgui: Any) -> None:
        """Leave half a line between one group's last row and the next heading."""
        imgui.table_next_row()
        imgui.table_next_column()
        imgui.dummy(imgui.ImVec2(0.0, imgui.get_text_line_height() / 2))

    @staticmethod
    def _paint_group(imgui: Any, group: KeyGroupRows) -> None:
        imgui.table_next_row()
        imgui.table_next_column()
        imgui.text_disabled(group.title)
        for entry in group.entries:
            imgui.table_next_row()
            imgui.table_next_column()
            imgui.text(entry.label)
            imgui.table_next_column()
            imgui.text(entry.chord)
