"""Keep one child list's header, text, hit targets and scroll gutter aligned."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Self

from punt_lux.display.browser_rows import BrowserHub, BrowserItem, BrowserRoom

if TYPE_CHECKING:
    from punt_lux.display.theme.palette import Palette, Rgba

__all__ = ["BrowserPane"]


@dataclass(frozen=True, slots=True)
class BrowserPane:
    """Use pixel offsets from the same origin in parent and child windows.

    The Display supplies the native ImGui module dynamically.
    """

    ui: Any
    palette: Palette
    width: int
    number_width: int = 0
    count_width: int = 0

    @classmethod
    def rooms(
        cls, ui: Any, palette: Palette, width: int, rooms: tuple[BrowserRoom, ...]
    ) -> Self:
        """Measure the number and frame columns once for the entire list."""
        numbers = max(
            [
                ui.calc_text_size("00").x,
                *(ui.calc_text_size(r.number_text).x for r in rooms),
            ]
        )
        counts = max(
            [
                ui.calc_text_size("Frames").x,
                *(ui.calc_text_size(str(r.frames)).x for r in rooms),
            ]
        )
        gap = round(ui.get_font_size() / 2)
        pane = cls(ui, palette, width, round(numbers) + gap, round(counts) + gap)
        if pane.wrap < ui.calc_text_size("Room").x:
            return cls(ui, palette, width)
        return pane

    @property
    def unit(self) -> float:
        return float(self.ui.get_font_size()) / 14

    @property
    def inset(self) -> int:
        return min(round(10 * self.unit), max(3, self.width // 12))

    @property
    def edge(self) -> int:
        return self.width - round(float(self.ui.get_style().scrollbar_size))

    @property
    def right(self) -> int:
        return self.edge - self.inset

    @property
    def left(self) -> int:
        return self.inset + self.number_width

    @property
    def wrap(self) -> int:
        return max(1, self.right - self.left - self.count_width)

    def color(self, ink: Rgba) -> int:
        return int(self.ui.get_color_u32(self.ui.ImVec4(*ink.as_tuple())))

    def text(
        self, origin: tuple[float, float], value: str, ink: Rgba, width: int = 0
    ) -> None:
        ui = self.ui
        ui.get_window_draw_list().add_text(
            ui.get_font(), ui.get_font_size(), origin, self.color(ink), value, width
        )

    def _aligned(self, origin: tuple[float, float], value: str, ink: Rgba) -> None:
        x, y = origin
        self.text((x + self.right - self.ui.calc_text_size(value).x, y), value, ink)

    def header(
        self, origin: tuple[float, float], label: str, display: str = ""
    ) -> None:
        x, y = origin
        self.text((x + self.left, y), label, self.palette.text)
        if self.number_width:
            self.text((x + self.inset, y), "#", self.palette.dim)
            self._aligned(origin, "Frames", self.palette.dim)
        elif display and self.ui.calc_text_size(label + "   " + display).x <= self.wrap:
            self._aligned(origin, display, self.palette.dim)

    def rule(self, start: tuple[float, float], end: tuple[float, float]) -> None:
        self.ui.get_window_draw_list().add_line(
            start, end, self.color(self.palette.hairline)
        )

    def _highlight(self, *, selected: bool, active: bool) -> None:
        ui = self.ui
        if not selected and not ui.is_item_hovered():
            return
        draw = ui.get_window_draw_list()
        a, b = ui.get_item_rect_min(), ui.get_item_rect_max()
        draw.add_rect_filled(a, b, self.color(self.palette.hover))
        if selected:
            ink = self.palette.ink if active else self.palette.dim
            draw.add_rect_filled(a, (a.x + round(2 * self.unit), b.y), self.color(ink))

    def _lines(
        self, entry: BrowserHub | BrowserRoom | BrowserItem
    ) -> tuple[str, str, int]:
        pos = self.ui.get_cursor_screen_pos()
        x, y = pos.x, pos.y
        if isinstance(entry, BrowserRoom):
            if entry.number is None:
                self.rule((x, y - 1), (x + self.edge, y - 1))
            if not self.number_width:
                name = f"{entry.number_text} {entry.name}".strip()
                return (
                    name,
                    f"{entry.frames} frame" + ("" if entry.frames == 1 else "s"),
                    0,
                )
            return entry.name, "", 0
        if isinstance(entry, BrowserHub):
            return entry.label, "Connected", round(15 * self.unit)
        if self.ui.get_cursor_pos_y() > 0:
            self.rule((x, y - 2), (x + self.edge, y - 2))
        return entry.title, entry.detail, 0

    def _reveal(self, top: float, height: float) -> None:
        ui = self.ui
        start = ui.get_window_pos().y
        if top < start or top + height > start + ui.get_window_height():
            ui.set_scroll_here_y(0 if height > ui.get_window_height() else 0.5)

    def row(
        self,
        entry: BrowserHub | BrowserRoom | BrowserItem,
        *,
        selected: bool,
        active: bool,
        reveal: bool,
    ) -> bool:
        ui, p = self.ui, self.palette
        pos = ui.get_cursor_screen_pos()
        x, y = pos.x, pos.y
        gap = round(7 * self.unit)
        title, detail, indent = self._lines(entry)
        first = ui.calc_text_size(title, wrap_width=self.wrap).y
        second = max(1, self.wrap - indent)
        height = first + 2 * gap
        if detail:
            height += gap + ui.calc_text_size(detail, wrap_width=second).y
        clicked = bool(ui.invisible_button("##row", (self.edge, height)))
        if reveal:
            self._reveal(y, height)
        if not ui.is_item_visible():
            return clicked
        self._highlight(selected=selected, active=active)
        y += gap
        self.text((x + self.left, y), title, p.text, self.wrap)
        if isinstance(entry, BrowserRoom) and self.number_width:
            self.text((x + self.inset, y), entry.number_text, p.dim)
            self._aligned((x, y), str(entry.frames), p.text if selected else p.dim)
        if detail:
            y += first + gap
            if indent:
                center = (x + self.left + indent / 4, y + ui.get_font_size() / 2)
                ui.get_window_draw_list().add_circle_filled(
                    center, indent / 4, self.color(p.ok)
                )
            self.text((x + self.left + indent, y), detail, p.dim, second)
        return clicked
