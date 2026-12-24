"""The Frames menu: what to do with every frame at once, then each frame in turn.

Split out of :class:`~punt_lux.display.menus.own_menus.OwnMenus` because the
frames are a concern of their own. That class knows about themes, opacity and
font size, none of which has anything to say about where a frame sits.

Every entry reads live state at the moment the menu is composed, from the list of
every frame of every Hub (two Hubs can hold a frame under one id), so a command
goes dim according to how the workspace is right now: Dock All wants something
on screen to send away, Undock All wants something docked to bring back, Tile
All wants a docked or floating frame to tile and tiling switched on.

Below a rule comes one entry per frame, docked or not. Choosing it brings that
frame forward, undocking it first (DES-103 decision 6), so a frame whose client
owns no menu of its own can still be reached from here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.menus.entries import MenuItem, MenuSeparator
from punt_lux.display.menus.hidden_id import MenuHiddenId
from punt_lux.display.menus.model import Submenu

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.display.replica.frame import Frame
    from punt_lux.wire.model.identity import HubId

__all__ = ["FrameEntries", "WindowsMenu"]


@final
class FrameEntries:
    """One entry per frame: choosing it focuses that frame, undocking it first."""

    _get_all: Callable[[], Sequence[Frame]]
    _addressing: AddressRendering
    _on_raise_frame: Callable[[str, HubId], None]
    __slots__ = ("_addressing", "_get_all", "_on_raise_frame")

    def __new__(
        cls,
        *,
        get_all: Callable[[], Sequence[Frame]],
        addressing: AddressRendering,
        on_raise_frame: Callable[[str, HubId], None],
    ) -> Self:
        self = super().__new__(cls)
        self._get_all = get_all
        self._addressing = addressing
        self._on_raise_frame = on_raise_frame
        return self

    def entries(self) -> list[MenuSeparator | MenuItem]:
        """Return a rule and one entry per frame, or nothing if there are none.

        Read from the list of every frame, not the flattened frame map: two Hubs
        can hold a frame under one id, and each of those frames has its own entry.
        """
        frames = list(self._get_all())
        if not frames:
            return []
        return [MenuSeparator(), *(self._frame_item(frame) for frame in frames)]

    def _frame_item(self, frame: Frame) -> MenuItem:
        """Build the entry, ImGui-keyed on ``(frame.hub, frame_id)``."""
        frame_id = frame.frame_id
        title = self._addressing.frame_title(frame)
        shown = f"{title} ▾" if frame.is_docked else title
        label = MenuHiddenId.compose(shown, f"{frame.hub.wire_token}:{frame_id}")
        return MenuItem(label, lambda: self._on_raise_frame(frame_id, frame.hub))


@final
class WindowsMenu:
    """Compose the Frames menu from the frames the display is holding."""

    _get_all: Callable[[], Sequence[Frame]]
    _on_tile_all: Callable[[], None]
    _can_tile: Callable[[], bool]
    _entries: FrameEntries
    __slots__ = (
        "_can_tile",
        "_entries",
        "_get_all",
        "_on_tile_all",
    )

    def __new__(
        cls,
        *,
        get_all: Callable[[], Sequence[Frame]],
        addressing: AddressRendering,
        on_tile_all: Callable[[], None],
        can_tile: Callable[[], bool],
        on_raise_frame: Callable[[str, HubId], None],
    ) -> Self:
        """Build the menu; ``can_tile`` says tiling is on and a frame is untiled."""
        self = super().__new__(cls)
        self._on_tile_all = on_tile_all
        self._can_tile = can_tile
        self._get_all = get_all
        self._entries = FrameEntries(
            get_all=get_all, addressing=addressing, on_raise_frame=on_raise_frame
        )
        return self

    def section(self) -> Submenu:
        """Build the menu: the commands for every frame, then each frame."""
        frames = list(self._get_all())
        return Submenu(
            "Frames",
            [
                MenuItem(
                    "Dock All",
                    self._dock_all,
                    enabled=any(frame.is_on_screen for frame in frames),
                ),
                MenuItem(
                    "Undock All",
                    self._undock_all,
                    enabled=any(not frame.is_on_screen for frame in frames),
                ),
                MenuItem("Tile All", self._on_tile_all, enabled=self._can_tile()),
                *self._entries.entries(),
            ],
        )

    def _dock_all(self) -> None:
        """Send every frame that is on screen, tiled or floating, to the dock."""
        for frame in self._get_all():
            if frame.is_on_screen:
                frame.minimize()

    def _undock_all(self) -> None:
        """Bring every docked frame back on screen, taking no focus."""
        for frame in self._get_all():
            frame.restore()
