"""WindowPlacement -- where each frame's ImGui window goes in one render pass."""

from __future__ import annotations

import dataclasses
from contextlib import nullcontext
from typing import TYPE_CHECKING, Any, ClassVar, Self

from punt_lux.display.frame_presentation import FramePresentation
from punt_lux.display.item_width import ItemWidth
from punt_lux.display.replica.frame_contents import FrameContents
from punt_lux.display.theme.float_border import FloatBorder
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.tile_border import TileBorder
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.title_bar_floor import TitleBarFloor
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from contextlib import AbstractContextManager

    from punt_lux.display.content_fits import ContentFits
    from punt_lux.display.replica import Frame

__all__ = ["WindowPlacement"]


@dataclasses.dataclass(frozen=True, slots=True)
class WindowPlacement:
    """The layout's answer for every frame in one render pass, and how to apply it.

    A tiled or full-screen frame is pinned to its rect every frame. A floating
    frame takes its seed rect on first use only, and any frame the layout leaves
    free takes a cascade slot offset from the previous one on first use only, so
    the user's own moves and resizes stick.
    A frame that declares no size opens at its content's size, capped at
    ``max_size`` (it scrolls past that).
    """

    placements: Mapping[HubScopedKey, Placement]
    max_size: tuple[float, float]
    fits: ContentFits
    frames: Sequence[Frame]
    is_tiling: bool = False
    shows_names: bool = True
    # The tile whose rename field stands where its name would be.
    renaming: HubScopedKey | None = None  # PY-TS-14 OK: None is no field open
    focus_target: HubScopedKey | None = None  # PY-TS-14 OK: absence is no claim
    selected: HubScopedKey | None = None  # PY-TS-14 OK: absence is no selection
    theme: LuxTheme = dataclasses.field(default_factory=LuxTheme.dark)
    revealed: frozenset[HubScopedKey] = frozenset()

    _FILL: ClassVar[float] = 0.75
    _CASCADE_BASE: ClassVar[tuple[float, float]] = (30.0, 40.0)
    _CASCADE_STEP: ClassVar[tuple[float, float]] = (30.0, 30.0)
    # Room left under a page-tall frame, so its bottom edge stays on screen.
    _PAGE_MARGIN: ClassVar[float] = 16.0
    # Title bar plus a couple of content lines, in title-bar heights.
    _MIN_BANDS: ClassVar[tuple[float, float]] = (8.0, 4.0)
    # A maximum no frame reaches, where only the minimum is wanted.
    _UNBOUNDED: ClassVar[float] = 1.0e9
    # What a content-fit window freed again is given for its first pass: ImGui
    # measures stretching widgets against the size the window has, so a window
    # that kept a tile's width fits to that width again unless it starts small.
    _SEED_SIZE: ClassVar[tuple[float, float]] = (1.0, 1.0)

    @classmethod
    def for_pass(
        cls,
        region: Any,  # imgui.ImVec2 -- imgui_bundle ships no type stubs
        *,
        placements: Mapping[HubScopedKey, Placement],
        frames: Sequence[Frame],
        fits: ContentFits,
        is_tiling: bool = False,
        shows_names: bool = True,
        renaming: HubScopedKey | None = None,  # PY-TS-14 OK: no field open
        focus_target: HubScopedKey | None = None,  # PY-TS-14 OK: absence is no claim
        selected: HubScopedKey | None = None,  # PY-TS-14 OK: absence is no selection
        theme: LuxTheme | None = None,  # PY-TS-14 OK: None is the default theme
        revealed: frozenset[HubScopedKey] = frozenset(),
    ) -> Self:
        """Build the placement of one render pass over ``frames``.

        A frame opens at most ``_FILL`` of the content ``region``, never below a
        floor of 400 by 300.
        """
        return cls(
            placements=placements,
            max_size=(
                max(400.0, region.x * cls._FILL),
                max(300.0, region.y * cls._FILL),
            ),
            fits=fits,
            frames=frames,
            is_tiling=is_tiling,
            shows_names=shows_names,
            renaming=renaming,
            focus_target=focus_target,
            selected=selected,
            theme=LuxTheme.dark() if theme is None else theme,
            revealed=revealed,
        )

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
            return self._begin_marked(frame, imgui, (label, p_open, flags))
        with FloatBorder(
            imgui, self.theme.palette, is_selected=self._is_selected(frame)
        ):
            label = TitleBarFloor(imgui).fitted_label(frame, label)
            expanded, still_open = imgui.begin(label, p_open, flags)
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

    def _claim_focus(self, frame: Frame, imgui: Any) -> None:
        """Focus the next window when the layout claims focus for ``frame``."""
        if HubScopedKey(frame.hub, frame.frame_id) == self.focus_target:
            imgui.set_next_window_focus()

    def _begin_marked(
        self, frame: Frame, imgui: Any, args: tuple[str, bool | None, int]
    ) -> tuple[bool, bool]:
        """Begin a tile's window under the border that marks selection."""
        border = TileBorder(imgui, self.theme, is_selected=self._is_selected(frame))
        with border:
            expanded, still_open = imgui.begin(*args)
        if expanded:
            border.leave_room_for_name()
        return expanded, still_open

    def place(self, frame: Frame, imgui: Any, title: str) -> None:
        """Set the next window's position and size for ``frame``.

        Args:
            frame: The frame about to be painted.
            imgui: The ImGui module, or its scripted stand-in.
            title: The window label ImGui will draw; text after ``##`` is hidden.
        """
        placement = self.of(frame)
        if placement.mode in (Mode.FREE, Mode.FREE_AGAIN):
            self._place_free(
                frame, imgui, title, is_again=placement.mode is Mode.FREE_AGAIN
            )
            return
        cond = self._cond(placement.mode, imgui)
        rect = placement.rect
        imgui.set_next_window_pos((rect.x, rect.y), cond)
        imgui.set_next_window_size((rect.width, rect.height), cond)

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
        """Return the flags the layout adds: a tile has no title bar, move or size.

        While tiling is on no frame window docks or takes a dock: the layout alone
        places frames, so ImGui's snap targets must not offer another way.
        """
        docking = self._docking_flags(imgui)
        if self._is_tile(frame):
            flags = imgui.WindowFlags_
            return int(
                flags.no_move.value
                | flags.no_resize.value
                | flags.no_title_bar.value
                | docking
            )
        # A float docks by its dash, so ImGui's collapse arrow is withheld.
        no_collapse = int(imgui.WindowFlags_.no_collapse.value)
        return self._owner_flags(frame, imgui) | docking | no_collapse

    def _docking_flags(self, imgui: Any) -> int:
        """Return ImGui's no-docking flag while tiling is on, else nothing."""
        return int(imgui.WindowFlags_.no_docking.value) if self.is_tiling else 0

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
        docking host, so the floats are lifted instead, in the order they already
        have: only a click or an arrival reorders them. They are lifted only when a
        tile covers one, which leaves a popup that sits above its float alone.
        """
        floats = self._windows(imgui, filter(self._is_float, frames), label)
        tiles = self._windows(imgui, filter(self._is_tile, frames), label)
        if max(tiles, default=-1) > min(floats, default=0):
            for window in floats.values():
                imgui.internal.bring_window_to_display_front(window)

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
        """Set a tile's name into its top border, or rule a float's title bar.

        Call inside the frame's window.
        """
        is_selected = self._is_selected(frame)
        if not self._is_tile(frame):
            border = FloatBorder(imgui, self.theme.palette, is_selected=is_selected)
            flags = frame.hints.flags
            border.paint_edges(
                has_title=not flags.get("no_title_bar", False),
                casts_shadow=not flags.get("no_background", False),
            )
        elif self.shows_names and HubScopedKey(frame.hub, frame.frame_id) != (
            self.renaming
        ):
            TileBorder(imgui, self.theme, is_selected=is_selected).paint_name(title)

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

        A tile or full-screen frame takes the size its rect gives it. A frame freed
        again that fits its content was seeded small by ``place``; it is given the
        one fitting pass a window that opens for the first time gets.
        """
        if self._is_refitting(frame, imgui):
            window = imgui.internal.get_current_window()
            window.auto_fit_frames_x = window.auto_fit_frames_y = 1
            window.auto_fit_only_grows = False
        if self.of(frame).mode in (
            Mode.FREE,
            Mode.FREE_AGAIN,
            Mode.FLOATING,
            Mode.RETURNING,
        ):
            self.fits.follow(frame, imgui.internal.get_current_window(), imgui)

    def _is_refitting(self, frame: Frame, imgui: Any) -> bool:
        """Return whether ``frame`` is freed again and sized by its content."""
        if self.of(frame).mode is not Mode.FREE_AGAIN:
            return False
        return FramePresentation.initial_size(frame, imgui) == (0.0, 0.0)

    def _place_free(
        self, frame: Frame, imgui: Any, title: str, *, is_again: bool
    ) -> None:
        """Place a free frame at its cascade slot and declared or content size.

        A frame opening for the first time takes them on first use only; one freed
        after being a tile takes them once, always, since ImGui kept the tile's rect.
        """
        cond = (imgui.Cond_.always if is_again else imgui.Cond_.first_use_ever).value
        x = self._CASCADE_BASE[0] + frame.cascade_index * self._CASCADE_STEP[0]
        y = self._CASCADE_BASE[1] + frame.cascade_index * self._CASCADE_STEP[1]
        width, height = FramePresentation.initial_size(frame, imgui)
        if self._is_refitting(frame, imgui):
            width, height = self._SEED_SIZE
        self._bound_fitted_size(frame, imgui, title)
        imgui.set_next_window_pos((x, y), cond)
        imgui.set_next_window_size((width, height), cond)

    def _bound_fitted_size(self, frame: Frame, imgui: Any, title: str) -> None:
        """Bound a frame that sizes to its content: its title below, ``max_size`` above.

        The floor keeps the whole title clear of the title bar's buttons when the
        content is tiny. A content-fit frame is also never narrower than a few
        title bars; past the cap it scrolls, and a title wider than the cap is
        cut short of the buttons. An ``auto_resize`` frame follows its content, so
        it takes the title's floor alone, and none without a title bar.
        """
        is_fit = FramePresentation.is_content_fit(frame)
        if not is_fit and not frame.hints.flags.get("auto_resize"):
            return
        max_width = self.max_size[0]
        title_floor = TitleBarFloor(imgui).minimum_width(frame, title, max_width)
        if not is_fit:
            if title_floor:
                imgui.set_next_window_size_constraints(
                    (title_floor, 0.0), (self._UNBOUNDED, self._UNBOUNDED)
                )
            return
        band = imgui.get_frame_height()
        width = min(max(self._MIN_BANDS[0] * band, title_floor), max_width)
        imgui.set_next_window_size_constraints(
            (width, self._MIN_BANDS[1] * band),
            (max_width, self._tallest(frame, imgui, title)),
        )

    def _tallest(self, frame: Frame, imgui: Any, title: str) -> float:
        """Return the height cap, never less than an open window already has.

        The cap bounds a fit to content. It comes from the frame cascade slot,
        which a restart can change under a window returned at its saved size. A
        frame freed from a tile still has the tile height, so it is capped.
        """
        cap = self.max_height(frame)
        window = imgui.internal.find_window_by_name(title)
        if window is None or self.of(frame).mode is Mode.FREE_AGAIN:
            return cap
        return max(cap, float(window.size_full.y))

    def max_height(self, frame: Frame) -> float:
        """Return the tallest a content-fit frame opens: a page reads top to bottom.

        A frame holding markdown may use the whole work area below its cascade
        slot; any other frame stops at ``max_size``.
        """
        if not FrameContents(frame.scenes.values()).holds_markdown:
            return self.max_size[1]
        slot_y = self._CASCADE_BASE[1] + frame.cascade_index * self._CASCADE_STEP[1]
        work_height = self.max_size[1] / self._FILL
        return max(self.max_size[1], work_height - slot_y - self._PAGE_MARGIN)
