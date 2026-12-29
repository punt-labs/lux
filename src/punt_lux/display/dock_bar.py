# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportMissingModuleSource=false
"""The strip along the bottom edge: the Rooms, then one pill per docked frame.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs. It is handed in
rather than imported so the bar paints into the caller's frame.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Protocol, Self, final

from imgui_bundle import ImVec2

from punt_lux.display.dock_pill import DockPill
from punt_lux.display.room_chips import RoomChips
from punt_lux.display.room_strip import ChipPairs, RoomStrip
from punt_lux.display.room_wheel import RoomWheel
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.scale import Scale
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from collections.abc import Container, Generator, Sequence

    from punt_lux.display.replica import Frame, SceneReplica
    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.display.theme.name_field import NameField
    from punt_lux.display.tiling.room import RoomEntry
    from punt_lux.display.tiling.tile_action import LayoutAction

__all__ = ["DockBar", "DockRooms"]

_PILL_SIDE = 10.0  # from the bar's ends
_PILL_TOP = 5.0  # leaves a 20 px chip in the 30 px bar
_PILL_GAP = 6.0
_GROUP_GAP = 8.0  # each side of the hairline between Rooms and pills
_HAIRLINE_TOP = 7.0
_WINDOW = "##dock_bar"


class BarNaming(Protocol):
    """The name field the bar draws in the current Room's chip."""

    @property
    # PY-TS-14 OK: None is no field open
    def name_field(self) -> NameField | None:
        """Return the open field."""
        ...

    def settle_name(self) -> None:
        """Close the field once its edit has ended."""
        ...


class BarEditing(Protocol):
    """The name fields, of which the bar draws the Room's."""

    @property
    def room(self) -> BarNaming:
        """Return the naming of the Room on screen."""
        ...


class DockRooms(Protocol):
    """The Rooms the bar lists, and what a click on one of them runs."""

    def room_entries(self) -> tuple[RoomEntry, ...]:
        """Return the Rooms, by number."""
        ...

    @property
    def editing(self) -> BarEditing:
        """Return the name fields; the bar draws the Room's."""
        ...

    def apply(self, action: LayoutAction) -> None:
        """Do what ``action`` asks."""
        ...

    def reclaim_focus(self) -> None:
        """Give window focus back to the frame that reads the keys."""
        ...

    def dock_order(self, docked: Sequence[Frame]) -> list[Frame]:
        """Return the docked frames from left to right."""
        ...


@final
class DockBar:
    """Lay the Room chips and docked pills out, and act on the one clicked.

    The bar is a window of its own, kept above every frame. A popup, a menu or a
    panel of the Display's covers it and takes its clicks. It never keeps keyboard
    focus: a click in it hands the focus back.
    What each pill looks like and where its edges are is
    :class:`~punt_lux.display.dock_pill.DockPill`'s; what the strip holds and in
    what order is here.

    One bar lasts as long as the frames it lists, so part of a wheel notch carries
    from one frame to the next.

    The bar is always there. Every docked frame gets a pill, and only a docked
    frame does; chips are never dropped, so a narrow bar leaves pills out.
    """

    _imgui: Any  # the caller's imgui module; imgui_bundle ships no type stubs
    _scenes: SceneReplica
    _addressing: AddressRendering
    _wheel: RoomWheel
    _pairs: ChipPairs
    _unlooked: Container[HubScopedKey]  # frames whose pill carries a dot
    __slots__ = ("_addressing", "_imgui", "_pairs", "_scenes", "_unlooked", "_wheel")

    @staticmethod
    def height() -> float:
        """Return the bar's height at the worn scale."""
        return Scale.px(LuxTheme.BAR_HEIGHT)

    @classmethod
    def area_above(cls, viewport: Any) -> Rect:
        """Return the area the bar leaves: the viewport's work area, less its height."""
        origin, size = viewport.work_pos, viewport.work_size
        return Rect(origin.x, origin.y, size.x, size.y - cls.height())

    def __new__(
        cls,
        scenes: SceneReplica,
        unlooked: Container[HubScopedKey] = frozenset(),
    ) -> Self:
        self = super().__new__(cls)
        self._scenes = scenes
        self._unlooked = unlooked
        self._wheel = RoomWheel()
        self._pairs = ChipPairs()
        return self

    def render(
        self, imgui: Any, addressing: AddressRendering, rooms: DockRooms
    ) -> None:
        """Paint the bar; a click switches or moves Rooms, or restores a pill."""
        self._imgui = imgui
        self._addressing = addressing
        viewport = imgui.get_main_viewport()
        top = viewport.pos.y + viewport.size.y - self.height()
        with self._window(
            left=viewport.pos.x,
            top=top,
            width=viewport.size.x,
            takes_keys=rooms.editing.room.name_field is not None,
        ):
            self._paint_chrome(left=viewport.pos.x, top=top, width=viewport.size.x)
            actions = self._paint_contents(
                rooms,
                ImVec2(
                    viewport.pos.x + Scale.px(_PILL_SIDE), top + Scale.px(_PILL_TOP)
                ),
                viewport.pos.x + viewport.size.x - Scale.px(_PILL_SIDE),
            )
        self._stay_on_top()
        rooms.editing.room.settle_name()
        for action in actions:
            rooms.apply(action)

    def _paint_contents(
        self, rooms: DockRooms, anchor: ImVec2, max_x: float
    ) -> tuple[LayoutAction, ...]:
        """Paint the chips and pills; return what the pointer asks of the chips."""
        imgui = self._imgui
        draw = imgui.get_window_draw_list()
        hovered = imgui.is_window_hovered()
        buttons = imgui.MouseButton_
        if hovered and any(
            imgui.is_mouse_clicked(b) for b in (buttons.left, buttons.right)
        ):
            # ImGui focuses a window on any click in it, and no flag stops that.
            rooms.reclaim_focus()
        docked = rooms.dock_order(self._scenes.docked_frames())
        chips = RoomChips(
            imgui,
            rooms.room_entries(),
            (anchor.x, max_x - self._pills_span(docked)),
            is_naming=rooms.editing.room.name_field is not None,
        )
        strip = RoomStrip(imgui, chips, anchor, rooms.editing.room.name_field)
        strip.paint(draw)
        completes = self._pairs.completes(
            imgui, on_chip=hovered and strip.is_over_a_chip
        )
        if docked:
            rule = strip.right + Scale.px(_GROUP_GAP)
            self._paint_hairline(draw, rule, anchor.y - Scale.px(_PILL_TOP))
            self._paint_pills(
                docked,
                ImVec2(rule + Scale.px(_GROUP_GAP + 1.0), anchor.y),
                max_x,
                clickable=hovered
                and not completes
                and imgui.is_mouse_clicked(imgui.MouseButton_.left),
            )
        scrolled = strip.scrolled(self._wheel, hovered=hovered)
        if not hovered:
            return scrolled
        return (*strip.clicked(completes_pair=completes), *scrolled)

    def _pill(self, frame: Frame, at: ImVec2) -> DockPill:
        """Build the pill of ``frame`` at ``at``."""
        height = self.height() - Scale.px(_PILL_TOP) * 2.0
        title = self._addressing.frame_title(frame)
        pill = DockPill.at(self._imgui, frame, title, at, height)
        is_marked = HubScopedKey(frame.hub, frame.frame_id) in self._unlooked
        return pill.marked() if is_marked else pill

    def _pills_span(self, docked: Sequence[Frame]) -> float:
        """Return how wide the hairline and every pill would be together."""
        if not docked:
            return 0.0
        widths = (self._pill(f, ImVec2(0.0, 0.0)).right for f in docked)
        gaps = Scale.px(_PILL_GAP) * (len(docked) - 1)
        return sum(widths) + gaps + Scale.px(_GROUP_GAP * 2.0 + 1.0)

    @contextmanager
    def _window(
        self, *, left: float, top: float, width: float, takes_keys: bool
    ) -> Generator[None]:
        """Hold the bare window the bar paints and is clicked in.

        takes_keys lets the keyboard into it, for the name field.
        """
        imgui = self._imgui
        flags = imgui.WindowFlags_
        imgui.set_next_window_pos((left, top))
        imgui.set_next_window_size((width, self.height()))
        imgui.push_style_var(imgui.StyleVar_.window_padding.value, (0.0, 0.0))
        imgui.push_style_var(imgui.StyleVar_.window_min_size.value, (1.0, 1.0))
        imgui.push_style_var(imgui.StyleVar_.window_border_size.value, 0.0)
        imgui.begin(
            _WINDOW,
            None,
            flags.no_decoration.value
            | flags.no_move.value
            | flags.no_saved_settings.value
            | flags.no_focus_on_appearing.value
            | (0 if takes_keys else flags.no_nav.value)
            | flags.no_background.value,
        )
        try:
            yield
        finally:
            imgui.end()
            imgui.pop_style_var(3)

    def _stay_on_top(self) -> None:
        """Keep the bar above every frame and below popups.

        The Display's own panels are painted later and raise themselves.
        """
        imgui = self._imgui
        if imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id.value):
            return
        if (window := imgui.internal.find_window_by_name(_WINDOW)) is not None:
            imgui.internal.bring_window_to_display_front(window)

    def _paint_hairline(self, draw: Any, left: float, top: float) -> None:
        """Rule off the Rooms from the docked pills."""
        imgui = self._imgui
        draw.add_rect_filled(
            ImVec2(left, top + Scale.px(_HAIRLINE_TOP)),
            ImVec2(left + Scale.px(1.0), top + self.height() - Scale.px(_HAIRLINE_TOP)),
            imgui.get_color_u32(imgui.get_style().color_(imgui.Col_.separator)),
        )

    def _paint_chrome(self, *, left: float, top: float, width: float) -> None:
        """Fill the bar's background and rule its top edge, in theme colours."""
        imgui = self._imgui
        draw = imgui.get_window_draw_list()
        style = imgui.get_style()
        draw.add_rect_filled(
            ImVec2(left, top),
            ImVec2(left + width, top + self.height()),
            imgui.get_color_u32(style.color_(imgui.Col_.menu_bar_bg)),
        )
        # A filled strip, not a line: a line is smoothed across two pixel rows.
        draw.add_rect_filled(
            ImVec2(left, top),
            ImVec2(left + width, top + Scale.px(1.0)),
            imgui.get_color_u32(style.color_(imgui.Col_.separator)),
        )

    def _paint_pills(
        self,
        docked: list[Frame],
        anchor: ImVec2,
        max_x: float,
        *,
        clickable: bool,
    ) -> None:
        """Lay pills out left to right, ending in an ellipsis when out of room.

        Room is kept for the ellipsis, so it always shows when a pill is left out.
        """
        imgui = self._imgui
        draw = imgui.get_window_draw_list()
        height = self.height() - Scale.px(_PILL_TOP) * 2.0
        pill_x = anchor.x

        ellipsis = imgui.calc_text_size("...").x + Scale.px(_PILL_GAP)

        for index, frame in enumerate(docked):
            pill = self._pill(frame, ImVec2(pill_x, anchor.y))
            kept = 0.0 if index == len(docked) - 1 else ellipsis
            if pill.right + kept > max_x:
                self._paint_ellipsis(draw, ImVec2(pill_x, anchor.y), height)
                return
            hovered = pill.hovered()
            pill.paint(draw, hovered=hovered)
            if hovered and clickable:
                pill.restore(self._scenes)
            pill_x = pill.right + Scale.px(_PILL_GAP)

    def _paint_ellipsis(self, draw: Any, anchor: ImVec2, height: float) -> None:
        """Say that pills were left out, where the next one would have gone."""
        imgui = self._imgui
        text = imgui.calc_text_size("...")
        draw.add_text(
            ImVec2(anchor.x, anchor.y + (height - text.y) * 0.5),
            imgui.get_color_u32(imgui.get_style().color_(imgui.Col_.text)),
            "...",
        )
