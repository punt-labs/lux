"""TerminalNameBox -- the rename field, drawn over a terminal frame's name.

It is a window of its own, so a tile's content and a title bar's clipping
cannot cover it, and it sits the same way on a tile, a float and full screen.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.fonts import FontLoader
from punt_lux.display.replica.address_rendering import AddressRendering
from punt_lux.display.theme.elided_name import ElidedName
from punt_lux.display.theme.float_border import FloatBorder
from punt_lux.display.theme.name_field import NameField
from punt_lux.display.theme.scale import Scale
from punt_lux.display.theme.tile_name import TileName
from punt_lux.display.title_bar_slots import TitleBarSlots

if TYPE_CHECKING:
    from punt_lux.display.replica import Frame
    from punt_lux.display.theme.lux_theme import LuxTheme
    from punt_lux.display.theme.palette import Rgba
    from punt_lux.display.tiling.terminal_naming import TerminalEdit

__all__ = ["NamePlace", "TerminalNameBox"]


@final
@dataclass(frozen=True, slots=True)
class NamePlace:
    """Where one frame's name sits on screen, and the frame it belongs to."""

    title: str  # the full name, as shown
    last: str  # its last part now, which a program can change under the field
    window_id: int
    is_tile: bool
    left: float  # where the name's first letter is
    limit: float  # where the name must end
    middle: float  # the height the name is centred on
    ceiling: float  # nothing is painted above this: the menu bar is there


@final
@dataclass(frozen=True, slots=True)
class RefusalBox:
    """Where a refusal's ground sits, and the width its words wrap at."""

    left: float
    top: float
    wrap: float
    width: float
    height: float  # nothing, with no refusal to show


@final
class TerminalNameBox:
    """Paint the open field in place of the name's last part, its refusal under it.

    The host and owner stay, cut from the front when the frame is narrow.
    """

    _WINDOW: ClassVar[str] = "##terminal_name"
    _WIDTH: ClassVar[float] = 220.0  # the field, where the frame has room
    _ROOM: ClassVar[float] = 24.0  # spare beside a longer text
    _PAD: ClassVar[float] = 6.0
    _RISE: ClassVar[float] = 4.0  # the field's height above its letters'

    _imgui: Any  # the caller's imgui module
    _theme: LuxTheme
    __slots__ = ("_imgui", "_theme")

    def __new__(cls, imgui: Any, theme: LuxTheme) -> Self:
        self = super().__new__(cls)
        self._imgui = imgui
        self._theme = theme
        return self

    def place(
        self, frame: Frame, title: str, label: str, *, is_tile: bool
    ) -> NamePlace:
        """Return where ``frame``'s name is, in the window labelled ``label``."""
        window = self._imgui.internal.find_window_by_name(label)
        pos, width = window.pos, window.size.x
        if is_tile:
            left = pos.x + TileName.inset()
            limit = pos.x + width - TileName.inset() + Scale.px(self._PAD)
            middle = pos.y + Scale.px(self._theme.TILE_BORDER) / 2.0
        else:
            band = FloatBorder.title_band()
            left = pos.x + FloatBorder.title_pad()
            limit = pos.x + width - TitleBarSlots.of(frame).reserved_width(band)
            middle = pos.y + band / 2.0
        last = AddressRendering.last_part(frame)
        ceiling = self._imgui.get_main_viewport().work_pos.y
        return NamePlace(title, last, window.id_, is_tile, left, limit, middle, ceiling)

    def is_under_pointer(
        self, place: NamePlace, others: frozenset[int], *, is_selected: bool
    ) -> bool:
        """Return whether the pointer is on the text of a tile's name.

        ``others`` are the other frames' windows: one over the name takes the click.
        """
        imgui = self._imgui
        if imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id.value):
            return False
        if imgui.is_any_item_hovered():
            return False
        hovered = imgui.get_current_context().hovered_window
        if hovered is not None and hovered.root_window.id_ in others:
            return False
        window = imgui.internal.find_window_by_id(place.window_id)
        name = TileName(imgui, self._theme, is_selected=is_selected)
        wide, high = name.extent(place.title, window.size.x)
        mouse = imgui.get_mouse_pos()
        return bool(
            place.left <= mouse.x <= place.left + wide
            and abs(mouse.y - place.middle) <= high / 2.0
        )

    def paint(self, edit: TerminalEdit, place: NamePlace) -> None:
        """Draw the head of the name, the field, and any refusal."""
        imgui = self._imgui
        head = place.title.removesuffix(place.last)
        height = imgui.get_font_size() + Scale.px(self._RISE)
        top = max(place.middle - height / 2.0, place.ceiling)
        span = place.limit - place.left
        # The box starts where the name's last part did, after the head's space.
        lead = NameField.lead(imgui)
        room = span - (imgui.calc_text_size(head).x if head else 0.0) - lead
        with FontLoader.header_face():
            least = imgui.calc_text_size(edit.field.text).x + Scale.px(self._ROOM)
            last = imgui.calc_text_size(place.last).x
        # The field gives up its spare before the owner is cut.
        wanted = max(min(Scale.px(self._WIDTH), room), least)
        if head:
            head = ElidedName(
                imgui,
                head + place.last,
                span - min(wanted, span) - lead + last,
                FontLoader.header_face,
            ).lead
        head_width = imgui.calc_text_size(head).x if head else 0.0
        start = place.left + head_width + lead
        right = min(start + wanted, place.limit)
        refusal = self._refusal_box(edit.refusal, place, start - lead, top + height)
        self._begin(place, top, height + refusal.height)
        self._back(place, top, height, right)
        if head:
            self._head(head, place, top, height)
        with FontLoader.header_face():
            edit.field.render(imgui, imgui.ImVec2(start, top), right, height)
        if edit.refusal:
            self._refusal(edit.refusal, refusal)
        imgui.end()
        imgui.pop_style_var(3)
        self._stay_on_top()

    def _begin(self, place: NamePlace, top: float, height: float) -> None:
        imgui = self._imgui
        pad = Scale.px(self._PAD)
        imgui.set_next_window_pos((place.left - pad, top))
        imgui.set_next_window_size((place.limit - place.left + pad, height))
        imgui.push_style_var(imgui.StyleVar_.window_padding.value, (0.0, 0.0))
        imgui.push_style_var(imgui.StyleVar_.window_min_size.value, (1.0, 1.0))
        imgui.push_style_var(imgui.StyleVar_.window_border_size.value, 0.0)
        flags = imgui.WindowFlags_
        imgui.begin(
            self._WINDOW,
            None,
            flags.no_decoration.value
            | flags.no_move.value
            | flags.no_saved_settings.value
            | flags.no_focus_on_appearing.value
            | flags.no_docking.value
            | flags.no_background.value,
        )

    def _back(self, place: NamePlace, top: float, height: float, right: float) -> None:
        """Cover the name the frame painted, on the grounds it was painted on.

        A tile's name straddles its top edge: the desktop above, the tile below,
        and the border line carried on where the old name reached past the field.
        """
        imgui = self._imgui
        palette = self._theme.palette
        with FontLoader.header_face():
            painted = imgui.calc_text_size(place.title).x
        end = min(max(right, place.left + painted), place.limit)
        left = place.left - Scale.px(2.0)
        bottom = top + height
        draw = imgui.get_window_draw_list()

        def fill(x0: float, y0: float, x1: float, y1: float, colour: Rgba) -> None:
            packed = imgui.get_color_u32(colour.as_tuple())
            draw.add_rect_filled(imgui.ImVec2(x0, y0), imgui.ImVec2(x1, y1), packed)

        if not place.is_tile:
            fill(left, top, end, bottom, palette.title)
            return
        half = Scale.px(self._theme.TILE_BORDER) / 2.0
        edge = max(place.middle - half, top)
        fill(left, top, end, edge, palette.desktop)
        fill(left, edge, end, bottom, palette.frame)
        if end > right:
            border = self._theme.border_for(is_selected=True)
            fill(right, edge, end, max(place.middle + half, edge), border)

    def _head(self, head: str, place: NamePlace, top: float, height: float) -> None:
        imgui = self._imgui
        palette = self._theme.palette
        colour = palette.dim if place.is_tile else palette.text
        draw = imgui.get_window_draw_list()
        below = top + (height - imgui.get_font_size()) / 2.0
        draw.add_text(
            imgui.ImVec2(place.left, below),
            imgui.get_color_u32(colour.as_tuple()),
            head,
        )

    def _refusal_box(
        self, reason: str, place: NamePlace, under: float, top: float
    ) -> RefusalBox:
        """Put the reason under the field, moved left only as far as it must be."""
        imgui = self._imgui
        pad = Scale.px(self._PAD)
        full = imgui.calc_text_size(reason).x + 2.0 * pad
        left = max(min(under, place.limit - full), place.left - pad)
        wrap = max(min(full, place.limit - left) - 2.0 * pad, 1.0)
        size = imgui.calc_text_size(reason, wrap_width=wrap)
        height = size.y + 2.0 * pad if reason else 0.0
        return RefusalBox(left, top, wrap, size.x + 2.0 * pad, height)

    def _refusal(self, reason: str, box: RefusalBox) -> None:
        """Say why the name was not taken, on a ground of its own under the field."""
        imgui = self._imgui
        pad = Scale.px(self._PAD)
        corner = imgui.ImVec2(box.left, box.top)
        far = imgui.ImVec2(box.left + box.width, box.top + box.height)
        draw = imgui.get_window_draw_list()
        palette = self._theme.palette
        draw.add_rect_filled(
            corner, far, imgui.get_color_u32(palette.floating.as_tuple())
        )
        draw.add_rect(corner, far, imgui.get_color_u32(palette.border.as_tuple()))
        imgui.set_cursor_screen_pos((box.left + pad, box.top + pad))
        imgui.push_text_wrap_pos(imgui.get_cursor_pos_x() + box.wrap)
        imgui.text_colored(imgui.ImVec4(*palette.error.as_tuple()), reason)
        imgui.pop_text_wrap_pos()

    def _stay_on_top(self) -> None:
        """Keep the box above every frame and below popups."""
        imgui = self._imgui
        if imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id.value):
            return
        window = imgui.internal.find_window_by_name(self._WINDOW)
        if window is not None:
            imgui.internal.bring_window_to_display_front(window)
