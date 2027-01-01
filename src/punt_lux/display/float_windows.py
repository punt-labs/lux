"""FloatWindows -- keep ImGui's floating windows over the tiles, in the order kept."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.tiling.place_key import PlaceKey

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    from punt_lux.display.float_stack import FloatStack
    from punt_lux.display.replica import Frame
    from punt_lux.display.window_placement import WindowPlacement
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["FloatWindows"]


@final
class FloatWindows:
    """The floating windows as ImGui has them, stacked over the tiles."""

    # Which float is in front of which, kept from pass to pass.
    _stack: FloatStack
    __slots__ = ("_stack",)

    def __new__(cls, stack: FloatStack) -> Self:
        self = super().__new__(cls)
        self._stack = stack
        return self

    def raise_over_tiles(
        self,
        imgui: Any,  # imgui_bundle ships no type stubs
        placement: WindowPlacement,
        label: Callable[[Frame], str],
    ) -> None:
        """Bring every floating frame above every tile, in the floats' own order.

        Call after all frames have begun. Focusing a tile raises it above the
        floats, and ImGui's own no-raise flag would send a new tile behind the
        desktop, so the floats are lifted instead, in the order they already
        have: only a click, an arrival or a return reorders them. They are
        lifted only when a tile covers one, which leaves a popup that sits above
        its float alone. A float that returned then takes its kept level.
        """
        frames = placement.frames
        floats = self._windows(imgui, filter(placement.has_title_bar, frames), label)
        tiled = [f for f in frames if not placement.has_title_bar(f)]
        self._clear(imgui, floats, self._windows(imgui, tiled, label))
        for frame in tiled:
            self._stack.forget(frame.key)
        if self._follow(imgui, floats) or placement.revealed:
            self._raise_popups(imgui)

    @staticmethod
    def _clear(
        imgui: Any,
        floats: Sequence[tuple[int, HubScopedKey, Any]],
        tiles: Sequence[tuple[int, HubScopedKey, Any]],
    ) -> None:
        """Lift the floats when a tile covers one of them."""
        lowest = floats[0][0] if floats else 0
        if tiles and tiles[-1][0] > lowest:
            for _, _, window in floats:
                imgui.internal.bring_window_to_display_front(window)

    def _follow(
        self, imgui: Any, floats: Sequence[tuple[int, HubScopedKey, Any]]
    ) -> bool:
        """Let the kept order take the floats in, and stack them as it then wants.

        Returns:
            Whether any window was moved.
        """
        windows = {PlaceKey.of(key): window for _, key, window in floats}
        found = list(windows)
        wanted = self._stack.restack(found)
        if wanted == found:
            return False
        self._apply(imgui, [windows[p] for p in wanted], windows[found[-1]])
        return True

    @staticmethod
    def _apply(imgui: Any, wanted: Sequence[Any], top: Any) -> None:
        """Stack ``wanted``, back to front, without passing anything above ``top``.

        ``top`` is the frontmost of them now, so dialogs, menus and panels over
        it stay over all of them.
        """
        internal = imgui.internal
        front = wanted[-1]
        if front.id_ != top.id_:
            windows = list(imgui.get_current_context().windows)
            start = next(i for i, w in enumerate(windows) if w.id_ == top.id_)
            above = next(
                (w for w in windows[start + 1 :] if w.root_window.id_ != top.id_),
                None,
            )
            if above is None:
                internal.bring_window_to_display_front(front)
            else:
                internal.bring_window_to_display_behind(front, above)
        for upper, lower in zip(wanted[::-1], wanted[-2::-1], strict=False):
            internal.bring_window_to_display_behind(lower, upper)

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
    ) -> list[tuple[int, HubScopedKey, Any]]:
        """Return the frames' windows back to front, each after its place in ImGui's.

        A frame that has no window is left out.
        """
        keys = cls._window_keys(imgui, frames, label)
        windows = imgui.get_current_context().windows
        return [
            (at, keys[window.id_], window)
            for at, window in enumerate(windows)
            if window.id_ in keys
        ]

    @staticmethod
    def _window_keys(
        imgui: Any, frames: Iterable[Frame], label: Callable[[Frame], str]
    ) -> dict[int, HubScopedKey]:
        """Return each existing frame window's ID with the frame's key.

        ImGui finds a window by the ID it hashes from the label. A window's stored
        name can be the one it was created with, so it may be stale after a rename.
        """
        find = imgui.internal.find_window_by_name
        return {
            window.id_: frame.key
            for frame in frames
            if (window := find(label(frame))) is not None
        }
