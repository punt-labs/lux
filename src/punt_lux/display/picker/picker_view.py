"""PickerView -- paints the two lists and the hint line, and reports mouse picks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.theme.scale import Scale
from punt_lux.kernel.local_host import LocalHost

if TYPE_CHECKING:
    from punt_lux.display.picker.picker_selection import Column, PickerSelection

__all__ = ["PickerView", "RowClick"]


@dataclass(frozen=True, slots=True)
class RowClick:
    """A row the mouse picked, and whether it was double-clicked."""

    column: Column
    index: int
    is_double: bool


@final
class PickerView:
    """Draw the picker inside its window; it holds no choice of its own.

    Colours come from the worn style: the list with the keys shows its row in
    the text colour inverted, the other in the quieter field colour. While the
    panel does not have the keyboard both are quiet and the hint is dimmed.

    ``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
    """

    _MAX_ROWS: ClassVar[int] = 10
    _PAD: ClassVar[float] = 6.0  # from a row's edge to its text
    _GAP: ClassVar[float] = 16.0  # between the two lists
    _KEY_PAD: ClassVar[float] = 3.0  # inside a key cap, each side
    _AFTER_KEY: ClassVar[float] = 4.0  # from a key cap to what it does
    _HINT_GAP: ClassVar[float] = 12.0
    _LOCAL: ClassVar[str] = "this machine"
    _HINTS: ClassVar[tuple[tuple[tuple[str, ...], str], ...]] = (
        (("↑↓",), "move"),
        (("Tab", "←→"), "other list"),
        (("Return",), "start"),
        (("Esc",), "cancel"),
    )

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def paint(
        self, imgui: Any, selection: PickerSelection, *, reveal: bool, focused: bool
    ) -> tuple[RowClick, ...]:
        """Draw both lists and the hint; return the rows the mouse picked.

        ``reveal`` scrolls the picked launcher into sight, after a key moved it.
        """
        clicks: list[RowClick] = []
        host_width = 0.0
        local = LocalHost.name()
        hosts = [
            (h.name, self._LOCAL if h.name == local else "") for h in selection.hosts
        ]
        launchers = [(item.label, "") for item in selection.launchers]
        rows = min(max(len(hosts), len(launchers)), self._visible_rows(imgui))
        height = rows * self._row_height(imgui)
        lists: tuple[tuple[Column, str, list[tuple[str, str]], int | None], ...] = (
            ("host", "Host", hosts, selection.host_index),
            ("launcher", "Launcher", launchers, selection.launcher_index),
        )
        for column, heading, items, index in lists:
            if column == "launcher":
                imgui.same_line(0.0, Scale.px(self._GAP))
            imgui.begin_group()
            width = self._width(imgui, heading, items)
            if column == "host":
                host_width = width
            else:  # the launchers take up the rest of the hint line
                rest = self._hints_width(imgui) - host_width - Scale.px(self._GAP)
                width = max(width, rest)
            imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + Scale.px(self._PAD))
            imgui.text_disabled(heading)
            # A click focuses the list, which must not take ImGui's own keys.
            no_nav = int(imgui.WindowFlags_.no_nav_inputs.value)
            imgui.begin_child(f"##{column}", imgui.ImVec2(width, height), 0, no_nav)
            strong = focused and column == selection.column
            clicks += self._paint_rows(
                imgui, column, items, index, strong=strong, reveal=reveal
            )
            imgui.end_child()
            imgui.end_group()
        imgui.separator()
        imgui.begin_disabled(not focused)
        self._paint_hints(imgui)
        imgui.end_disabled()
        return tuple(clicks)

    def _paint_rows(
        self,
        imgui: Any,
        column: Column,
        items: list[tuple[str, str]],
        index: int | None,  # PY-TS-14 OK: nothing may be picked
        *,
        strong: bool,
        reveal: bool,
    ) -> list[RowClick]:
        """Draw one list's rows, ``index`` picked; return those the mouse picked."""
        clicks: list[RowClick] = []
        for position, (label, note) in enumerate(items):
            picked = position == index
            clicked, double = self._row(
                imgui, (position, label, note), picked=picked, strong=strong
            )
            if picked and reveal:
                imgui.set_scroll_here_y()
            if clicked:
                clicks.append(RowClick(column, position, double))
        return clicks

    def _row(
        self, imgui: Any, row: tuple[int, str, str], *, picked: bool, strong: bool
    ) -> tuple[bool, bool]:
        """Draw one row; return whether it was clicked, and double-clicked."""
        position, label, note = row
        style = imgui.get_style()
        fill = imgui.Col_.text if strong else imgui.Col_.frame_bg_active
        ink = style.color_(imgui.Col_.window_bg if strong else imgui.Col_.text)
        imgui.push_style_color(imgui.Col_.header.value, style.color_(fill))
        imgui.push_style_color(imgui.Col_.header_hovered.value, style.color_(fill))
        if not picked:
            imgui.push_style_color(
                imgui.Col_.header_hovered.value,
                style.color_(imgui.Col_.frame_bg_hovered),
            )
        else:
            imgui.push_style_color(imgui.Col_.text.value, ink)
        flags = imgui.SelectableFlags_.allow_double_click.value
        start = imgui.get_cursor_pos_x()
        width = imgui.get_content_region_avail().x
        clicked, _ = imgui.selectable(f"##{position}", picked, flags)
        double = clicked and imgui.is_mouse_double_clicked(imgui.MouseButton_.left)
        imgui.same_line(start + Scale.px(self._PAD))
        if not picked:
            imgui.text(label)
        else:
            imgui.text_colored(ink, label)
        if note:
            imgui.same_line(
                start + width - imgui.calc_text_size(note).x - Scale.px(self._PAD)
            )
            if picked:
                imgui.text(note)
            else:
                imgui.text_disabled(note)
        imgui.pop_style_color(3)
        return bool(clicked), bool(double)

    def _width(self, imgui: Any, heading: str, items: list[tuple[str, str]]) -> float:
        """Return a list's width: its widest row, with a gap before any note."""
        gap = 3 * imgui.calc_text_size("M").x
        widest = max(
            imgui.calc_text_size(label).x
            + (gap + imgui.calc_text_size(note).x if note else 0.0)
            for label, note in (*items, (heading, ""))
        )
        room = 2 * Scale.px(self._PAD) + imgui.get_style().scrollbar_size
        return float(max(widest + room, 12 * imgui.calc_text_size("M").x))

    def _visible_rows(self, imgui: Any) -> int:
        """Return how many rows fit before a list scrolls."""
        view = imgui.get_main_viewport().size.y
        fit = int(view * 0.6 / self._row_height(imgui))
        return max(3, min(self._MAX_ROWS, fit))

    @staticmethod
    def _row_height(imgui: Any) -> float:
        return float(imgui.get_text_line_height() + imgui.get_style().item_spacing.y)

    def _hints_width(self, imgui: Any) -> float:
        """Return how wide the hint line is drawn."""
        pad = Scale.px(self._KEY_PAD)
        after = Scale.px(self._AFTER_KEY)
        width = Scale.px(self._HINT_GAP) * (len(self._HINTS) - 1)
        for keys, does in self._HINTS:
            caps = sum(imgui.calc_text_size(key).x + 2 * pad for key in keys)
            width += caps + after * len(keys) + imgui.calc_text_size(does).x
        return float(width)

    def _paint_hints(self, imgui: Any) -> None:
        """Draw the keys on one dim line, each key boxed."""
        pad = Scale.px(self._KEY_PAD)
        for position, (keys, does) in enumerate(self._HINTS):
            if position:
                imgui.same_line(0.0, Scale.px(self._HINT_GAP))
            for key in keys:
                self._paint_cap(imgui, key)
                imgui.same_line(0.0, pad + Scale.px(self._AFTER_KEY))
            imgui.text_disabled(does)

    def _paint_cap(self, imgui: Any, key: str) -> None:
        """Draw ``key`` in a box."""
        pad = Scale.px(self._KEY_PAD)
        origin = imgui.get_cursor_screen_pos()
        size = imgui.calc_text_size(key)
        imgui.get_window_draw_list().add_rect(
            imgui.ImVec2(origin.x, origin.y - Scale.px(1.0)),
            imgui.ImVec2(origin.x + size.x + 2 * pad, origin.y + size.y + pad / 2),
            imgui.get_color_u32(imgui.Col_.text_disabled.value),
            pad,
        )
        imgui.set_cursor_screen_pos(imgui.ImVec2(origin.x + pad, origin.y))
        imgui.text_disabled(key)
