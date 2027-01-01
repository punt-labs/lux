"""WindowPlacement -- where each frame's ImGui window goes in one render pass."""

from __future__ import annotations

import dataclasses
from contextlib import nullcontext
from typing import TYPE_CHECKING, Any, Self

from punt_lux.display.free_window import FreeWindow
from punt_lux.display.item_width import ItemWidth
from punt_lux.display.keys.typing_target import TypingReach, TypingTarget
from punt_lux.display.theme.float_border import FloatBorder
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.tile_border import TileBorder
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.title_bar_floor import TitleBarFloor
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from contextlib import AbstractContextManager

    from punt_lux.display.content_fits import ContentFits
    from punt_lux.display.replica import Frame

__all__ = ["WindowPlacement"]

_NO_AREA = Rect(0.0, 0.0, 0.0, 0.0)


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class TileTitles:
    """Which tiles show a title and source instead of a rename field."""

    visible: bool = True
    renaming: HubScopedKey | None = None  # No terminal is being renamed.

    def shows(self, key: HubScopedKey) -> bool:
        """Return whether this tile has room for its normal title."""
        return self.visible and key != self.renaming


_ALL_TITLES = TileTitles()


@dataclasses.dataclass(frozen=True, slots=True)
class WindowPlacement:
    """The layout's answer for every frame in one render pass, and how to apply it.

    A tiled or full-screen frame is pinned to its rect every frame. A floating
    frame takes its seed rect on first use only, and any frame the layout leaves
    free is a ``FreeWindow``'s to size, position and hold.
    """

    placements: Mapping[HubScopedKey, Placement]
    max_size: tuple[float, float]
    fits: ContentFits
    frames: Sequence[Frame]
    titles: TileTitles = _ALL_TITLES
    focus_target: HubScopedKey | None = None  # PY-TS-14 OK: absence is no claim
    selected: HubScopedKey | None = None  # PY-TS-14 OK: absence is no selection
    theme: LuxTheme = dataclasses.field(default_factory=LuxTheme.dark)
    typing: TypingReach = dataclasses.field(default_factory=TypingReach)
    revealed: frozenset[HubScopedKey] = frozenset()
    unlooked: frozenset[HubScopedKey] = frozenset()  # frames that carry a dot
    # Between the menu bar and the Room bar; empty leaves frames unbounded.
    work_area: Rect = _NO_AREA

    @classmethod
    def for_pass(
        cls,
        region: Any,  # imgui.ImVec2 -- imgui_bundle ships no type stubs
        *,
        placements: Mapping[HubScopedKey, Placement],
        frames: Sequence[Frame],
        fits: ContentFits,
        titles: TileTitles = _ALL_TITLES,
        focus_target: HubScopedKey | None = None,  # PY-TS-14 OK: absence is no claim
        selected: HubScopedKey | None = None,  # PY-TS-14 OK: absence is no selection
        typing: TypingReach | None = None,  # PY-TS-14 OK: None reaches no frame
        theme: LuxTheme | None = None,  # PY-TS-14 OK: None is the default theme
        revealed: frozenset[HubScopedKey] = frozenset(),
        unlooked: frozenset[HubScopedKey] = frozenset(),
        work_area: Rect = _NO_AREA,
    ) -> Self:
        """Build the placement of one render pass over ``frames``.

        A free frame opens no larger than ``FreeWindow.size_cap(region)``.
        """
        return cls(
            placements=placements,
            max_size=FreeWindow.size_cap(region),
            fits=fits,
            frames=frames,
            titles=titles,
            focus_target=focus_target,
            selected=selected,
            typing=TypingReach() if typing is None else typing,
            theme=LuxTheme.dark() if theme is None else theme,
            revealed=revealed,
            unlooked=unlooked,
            work_area=work_area,
        )

    @property
    def shows_names(self) -> bool:
        """Return the user's setting for tile names."""
        return self.titles.visible

    def of(self, frame: Frame) -> Placement:
        """Return how the layout places ``frame``; free when it does not."""
        return self.placements.get(
            HubScopedKey(frame.hub, frame.frame_id), Placement.free()
        )

    def begin(
        self,
        frame: Frame,
        imgui: Any,
        label: str,
        *,
        p_open: bool | None,  # PY-TS-14 OK: ImGui's None means no close button
        flags: int,
    ) -> tuple[bool, bool]:
        """Place ``frame``, take focus if claimed, and begin its window.

        A tile or full-screen frame also gets the layout's flags and the border
        that tells the selected tile from the others.
        """
        self.place(frame, imgui, label)
        self._claim_focus(frame, imgui)
        flags |= self.window_flags(frame, imgui)
        flags |= self._reveal_flags(frame, imgui)
        if self.of(frame).mode in (Mode.TILED, Mode.FULLSCREEN):
            began = self._begin_marked(frame, imgui, (label, p_open, flags))
            self._note_typing(frame)
            return began
        with FloatBorder(
            imgui, self.theme.palette, is_selected=self._is_selected(frame)
        ):
            is_dotted = HubScopedKey(frame.hub, frame.frame_id) in self.unlooked
            floor = TitleBarFloor(imgui)
            label = floor.fitted_label(frame, label, dotted=is_dotted)
            expanded, still_open = imgui.begin(label, p_open, flags)
        self._note_typing(frame)
        return expanded, still_open

    def _reveal_flags(self, frame: Frame, imgui: Any) -> int:
        """Return the flag that keeps a window a Room switch brought back quiet.

        ImGui focuses a window that reappears, which would take the keys and the
        front from the Room's selected frame.
        """
        if HubScopedKey(frame.hub, frame.frame_id) in self.revealed:
            return int(imgui.WindowFlags_.no_focus_on_appearing.value)
        return 0

    def _is_selected(self, frame: Frame) -> bool:
        return HubScopedKey(frame.hub, frame.frame_id) == self.selected

    def _note_typing(self, frame: Frame) -> None:
        """Tell the frame's widgets whether typing would reach it."""
        TypingTarget.shared().begun(
            self.typing, HubScopedKey(frame.hub, frame.frame_id)
        )

    def _claim_focus(self, frame: Frame, imgui: Any) -> None:
        """Focus the next window when the layout claims focus for ``frame``."""
        if HubScopedKey(frame.hub, frame.frame_id) == self.focus_target:
            imgui.set_next_window_focus()

    def _begin_marked(
        self, frame: Frame, imgui: Any, args: tuple[str, bool | None, int]
    ) -> tuple[bool, bool]:
        """Begin a tile's window under the border that marks selection."""
        border = self._tile_border(frame, imgui)
        with border:
            expanded, still_open = imgui.begin(*args)
        if expanded:
            border.leave_room_for_name()
        return expanded, still_open

    def _tile_border(self, frame: Frame, imgui: Any) -> TileBorder:
        return TileBorder(
            imgui,
            self.theme,
            is_selected=self._is_selected(frame),
            is_input_owner=HubScopedKey(frame.hub, frame.frame_id) == self.typing.owner,
        )

    def place(self, frame: Frame, imgui: Any, title: str) -> None:
        """Set the next window's position and size for ``frame``.

        Args:
            frame: The frame about to be painted.
            imgui: The ImGui module, or its scripted stand-in.
            title: The window label ImGui will draw; text after ``##`` is hidden.
        """
        placement, window = self.of(frame), self._free_window()
        if placement.mode in (Mode.FREE, Mode.FREE_AGAIN):
            window.place(frame, imgui, title, placement)
        else:
            cond, rect = self._cond(placement.mode, imgui), placement.rect
            imgui.set_next_window_pos((rect.x, rect.y), cond)
            imgui.set_next_window_size((rect.width, rect.height), cond)
        if self._is_tile(frame):
            return
        if window.opens_anew(frame, imgui, placement.mode):
            window.seed(frame, imgui, title, placement.mode)
        else:
            window.place_held(imgui, title, placement.mode)

    @staticmethod
    def _cond(mode: Mode, imgui: Any) -> int:
        """Return when the layout's rect applies: every frame, or first use only.

        A floating frame is only seeded, so the user's moves and resizes stick.
        """
        cond = (
            imgui.Cond_.first_use_ever if mode is Mode.FLOATING else imgui.Cond_.always
        )
        return int(cond.value)

    def window_flags(self, frame: Frame, imgui: Any) -> int:
        """Return the flags the layout adds: a tile has no title bar, move or size."""
        if self._is_tile(frame):
            flags = imgui.WindowFlags_
            return int(
                flags.no_move.value | flags.no_resize.value | flags.no_title_bar.value
            )
        # A float docks by its dash, so ImGui's collapse arrow is withheld.
        no_collapse = int(imgui.WindowFlags_.no_collapse.value)
        return self._owner_flags(frame, imgui) | no_collapse

    def _owner_flags(self, frame: Frame, imgui: Any) -> int:
        """Return the flag that keeps a float from rising when focus is only for keys.

        A float that is not the selected frame but holds focus so typed keys reach
        it must not come in front of the float that was selected or arrived.
        """
        if self._holds_focus_for_keys(frame):
            return int(imgui.WindowFlags_.no_bring_to_front_on_focus.value)
        return 0

    def _holds_focus_for_keys(self, frame: Frame) -> bool:
        key = HubScopedKey(frame.hub, frame.frame_id)
        return key == self.focus_target and key != self.selected

    def raise_floats(
        self, imgui: Any, frames: Sequence[Frame], label: Callable[[Frame], str]
    ) -> None:
        """Bring every floating frame above every tile, keeping their own order.

        Call after all frames have begun. Focusing a tile raises it above the
        floats, and ImGui's own no-raise flag would send a new tile behind the
        desktop, so the floats are lifted instead, in the order they already
        have: only a click or an arrival reorders them. They are lifted only when a
        tile covers one, which leaves a popup that sits above its float alone.
        """
        floats = self._windows(imgui, filter(self._is_float, frames), label)
        tiles = self._windows(imgui, filter(self._is_tile, frames), label)
        if max(tiles, default=-1) > min(floats, default=0):
            for window in floats.values():
                imgui.internal.bring_window_to_display_front(window)
        if self.revealed:
            self._raise_popups(imgui)

    @staticmethod
    def _raise_popups(imgui: Any) -> None:
        """Keep open dialogs and menus above a window that appeared without focus.

        ImGui puts a new window behind a modal only when the window takes focus.
        """
        for popup in imgui.get_current_context().open_popup_stack:
            if popup.window is not None:
                imgui.internal.bring_window_to_display_front(popup.window)

    @classmethod
    def _windows(
        cls, imgui: Any, frames: Iterable[Frame], label: Callable[[Frame], str]
    ) -> dict[int, Any]:
        """Return the frames' windows back to front, keyed by place in ImGui's order.

        A frame that has no window is left out.
        """
        ids = cls._window_ids(imgui, map(label, frames))
        windows = imgui.get_current_context().windows
        return {i: window for i, window in enumerate(windows) if window.id_ in ids}

    @staticmethod
    def _window_ids(imgui: Any, labels: Iterable[str]) -> set[int]:
        """Return the IDs of the windows that exist for ``labels``.

        ImGui finds a window by the ID it hashes from the label. A window's stored
        name can be the one it was created with, so it may be stale after a rename.
        """
        found = map(imgui.internal.find_window_by_name, labels)
        return {window.id_ for window in found if window is not None}

    def _is_float(self, frame: Frame) -> bool:
        return not self._is_tile(frame)

    def has_title_bar(self, frame: Frame) -> bool:
        """Return whether ``frame`` shows a title bar; a tile has none."""
        return not self._is_tile(frame)

    def _is_tile(self, frame: Frame) -> bool:
        return self.of(frame).mode in (Mode.TILED, Mode.FULLSCREEN)

    def paint_name(self, frame: Frame, imgui: Any, title: str) -> None:
        """Set a tile's name and mark into its border, or rule a float's title bar.

        Call inside the frame's window.
        """
        key = HubScopedKey(frame.hub, frame.frame_id)
        if not self._is_tile(frame):
            self._paint_float(frame, imgui, is_unlooked=key in self.unlooked)
            return
        tile = self._tile_border(frame, imgui)
        tile.paint_mark()  # first: the name breaks it, as it breaks the border
        if self.titles.shows(key):
            tile.paint_frame_name(title, frame)
        if key in self.unlooked:
            tile.paint_dot()

    def _paint_float(self, frame: Frame, imgui: Any, *, is_unlooked: bool) -> None:
        border = FloatBorder(
            imgui, self.theme.palette, is_selected=self._is_selected(frame)
        )
        flags = frame.hints.flags
        has_title = not flags.get("no_title_bar", False)
        border.paint_edges(
            has_title=has_title, casts_shadow=not flags.get("no_background", False)
        )
        if is_unlooked and has_title:
            border.paint_dot()

    def content_clip(self, frame: Frame, imgui: Any) -> AbstractContextManager[None]:
        """Keep a tile's scrolled content out from under its name.

        A float's title bar already clips its content. Call inside the window.
        """
        if not self._is_tile(frame):
            return nullcontext()
        return self._tile_border(frame, imgui).content_below_name()

    def item_width(self, frame: Frame, imgui: Any) -> AbstractContextManager[None]:
        """Fix the width of inputs and combos in a content-fit frame.

        A tile or full-screen frame keeps ImGui's width, a share of the window, so
        an input and its label fit the tile the layout gave it.

        ImGui's default is a share of the window's width, which a window that sizes
        to its content has not settled on: the frame was fitted to inputs of one
        width and then drew them wider, pushing their labels past its edge.
        """
        if self.of(frame).mode in (Mode.TILED, Mode.FULLSCREEN):
            return nullcontext()
        return ItemWidth(frame, imgui)

    def keep_fitted(self, frame: Frame, imgui: Any) -> None:
        """Keep a content-fit frame sized to its content; call right after ``begin``.

        A tile or full-screen frame takes the size its rect gives it.
        """
        mode = self.of(frame).mode
        if mode not in (Mode.TILED, Mode.FULLSCREEN):
            self._free_window().keep(frame, imgui, mode)

    def _free_window(self) -> FreeWindow:
        return FreeWindow(self.max_size, self.work_area, self.fits)
