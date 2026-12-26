"""The Frames menu: what to do with every frame at once, then each frame in turn.

Split out of :class:`~punt_lux.display.menus.own_menus.OwnMenus` because the
frames are a concern of their own. That class knows about themes, opacity and
font size, none of which has anything to say about where a frame sits.

Every entry reads live state at the moment the menu is composed, from the list of
every frame of every Hub (two Hubs can hold a frame under one id), so a command
goes dim according to how the workspace is right now: Dock All wants something
on screen to send away, Undock All wants something docked to bring back, Tile
All wants a docked or floating frame to tile and tiling switched on.

Move to Room sends the selected frame to another Room. Below a rule comes one
entry per frame of every Room, docked or not. Choosing it goes to that frame's
Room and brings it forward, undocking it first, so a frame whose client owns no
menu of its own can still be reached from here. Dock All takes the current
Room's frames only.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.display.menus.entries import MenuItem, MenuSeparator
from punt_lux.display.menus.hidden_id import MenuHiddenId
from punt_lux.display.menus.model import Submenu
from punt_lux.display.tiling.tile_action import MoveToRoom
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.display.replica.frame import Frame
    from punt_lux.display.tiling.tile_action import LayoutAction
    from punt_lux.wire.model.identity import HubId

__all__ = ["FrameEntries", "MenuRooms", "WindowsMenu"]


class MenuRooms(Protocol):
    """What the Frames menu reads of the Rooms, and asks of them."""

    @property
    def current_room(self) -> int:
        """Return the number of the Room on screen."""
        ...

    @property
    def selected(self) -> HubScopedKey | None:  # PY-TS-14 OK: nothing may be selected
        """Return the selected frame."""
        ...

    def offered_rooms(self) -> tuple[int, ...]:
        """Return the Rooms a frame may be moved to."""
        ...

    def room_of(self, frame: HubScopedKey) -> int:
        """Return the Room of a frame on screen."""
        ...

    def apply(self, action: LayoutAction) -> None:
        """Do what ``action`` asks."""
        ...


@final
class FrameEntries:
    """One entry per frame: choosing it focuses that frame, undocking it first."""

    _get_all: Callable[[], Sequence[Frame]]
    _addressing: AddressRendering
    _on_raise_frame: Callable[[str, HubId], None]
    _rooms: MenuRooms
    __slots__ = ("_addressing", "_get_all", "_on_raise_frame", "_rooms")

    def __new__(
        cls,
        *,
        get_all: Callable[[], Sequence[Frame]],
        addressing: AddressRendering,
        on_raise_frame: Callable[[str, HubId], None],
        rooms: MenuRooms,
    ) -> Self:
        self = super().__new__(cls)
        self._rooms = rooms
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
        shown = self._shown(frame)
        label = MenuHiddenId.compose(shown, f"{frame.hub.wire_token}:{frame_id}")
        return MenuItem(label, lambda: self._on_raise_frame(frame_id, frame.hub))

    def _shown(self, frame: Frame) -> str:
        """Return the frame's title, marked when docked or in another Room."""
        title = self._addressing.frame_title(frame)
        if frame.is_docked:
            return f"{title} ▾"
        room = self._rooms.room_of(HubScopedKey(frame.hub, frame.frame_id))
        return title if room == self._rooms.current_room else f"{title} · {room}"


@final
class WindowsMenu:
    """Compose the Frames menu from the frames the display is holding."""

    _get_all: Callable[[], Sequence[Frame]]
    _on_tile_all: Callable[[], None]
    _can_tile: Callable[[], bool]
    _entries: FrameEntries
    _rooms: MenuRooms
    __slots__ = (
        "_can_tile",
        "_entries",
        "_get_all",
        "_on_tile_all",
        "_rooms",
    )

    def __new__(
        cls,
        *,
        get_all: Callable[[], Sequence[Frame]],
        addressing: AddressRendering,
        on_tile_all: Callable[[], None],
        can_tile: Callable[[], bool],
        on_raise_frame: Callable[[str, HubId], None],
        rooms: MenuRooms,
    ) -> Self:
        """Build the menu; ``can_tile`` says tiling is on and a frame is untiled."""
        self = super().__new__(cls)
        self._rooms = rooms
        self._on_tile_all = on_tile_all
        self._can_tile = can_tile
        self._get_all = get_all
        self._entries = FrameEntries(
            get_all=get_all,
            addressing=addressing,
            on_raise_frame=on_raise_frame,
            rooms=rooms,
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
                    enabled=any(self._is_here(frame) for frame in frames),
                ),
                MenuItem(
                    "Undock All",
                    self._undock_all,
                    enabled=any(not frame.is_on_screen for frame in frames),
                ),
                MenuItem("Tile All", self._on_tile_all, enabled=self._can_tile()),
                self._move_menu(),
                *self._entries.entries(),
            ],
        )

    def _dock_all(self) -> None:
        """Send every frame of the current Room to the dock."""
        for frame in [f for f in self._get_all() if self._is_here(f)]:
            frame.minimize()

    def _is_here(self, frame: Frame) -> bool:
        """Return whether ``frame`` is on screen in the current Room."""
        key = HubScopedKey(frame.hub, frame.frame_id)
        rooms = self._rooms
        return frame.is_on_screen and rooms.room_of(key) == rooms.current_room

    def _move_menu(self) -> Submenu:
        """Build Move to Room: the current Room is checked and takes no click."""
        return Submenu(
            "Move to Room",
            [self._move_item(number) for number in self._rooms.offered_rooms()],
        )

    def _move_item(self, number: int) -> MenuItem:
        is_current = number == self._rooms.current_room
        return MenuItem(
            f"Room {number}",
            lambda: self._rooms.apply(MoveToRoom(number)),
            checked=is_current,
            enabled=self._rooms.selected is not None and not is_current,
        )

    def _undock_all(self) -> None:
        """Bring every docked frame back on screen, taking no focus."""
        for frame in self._get_all():
            frame.restore()
