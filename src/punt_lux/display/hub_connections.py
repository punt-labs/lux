"""Join live Hub inventory to the Display's own Room assignments for Help."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, final

from punt_lux.display.browser_rows import BrowserHub, BrowserItem, BrowserRoom
from punt_lux.display.replica.address_rendering import AddressRendering
from punt_lux.display.replica.frame_contents import FrameContents
from punt_lux.wire.model.id_separator import ID_SEPARATOR

if TYPE_CHECKING:
    from punt_lux.display.replica import Frame, SceneReplica
    from punt_lux.display.replica.hub_inventory import HubInventory, InventoryClient
    from punt_lux.display.tiled_frames import TiledFrames
    from punt_lux.display.tiling.room import Room
    from punt_lux.wire.model.hub_id import HubId


@final
@dataclass(slots=True)
class _Contents:
    """Count windows separately from clients, including windows with no owner."""

    items: list[BrowserItem] = field(default_factory=list[BrowserItem])
    frames: int = 0

    def add_frame(self, frame: Frame, detail: str) -> None:
        self.frames += 1
        title = (
            AddressRendering.last_part(frame).rsplit(ID_SEPARATOR, 1)[-1] or "Untitled"
        )
        if frame.is_docked:
            detail += " · Docked"
        self.items.append(BrowserItem(f"frame:{frame.frame_id}", title, detail))

    def add_client(self, client: InventoryClient, *, owns_frames: bool) -> None:
        state = "Frames elsewhere" if owns_frames else "No frame"
        detail = " · ".join(filter(None, (client.project, state)))
        self.items.append(
            BrowserItem(f"client:{client.key}", client.name or "Unnamed client", detail)
        )

    def row(self, room: Room) -> BrowserRoom:
        return BrowserRoom(
            room.id, room.number, room.name or "Unnamed", self.frames, tuple(self.items)
        )

    def unplaced(self) -> BrowserRoom:
        return BrowserRoom("none", None, "None", self.frames, tuple(self.items))


@final
@dataclass(slots=True)
class _HubRooms:
    """Match only this Hub's scene keys. A client can own frames in other Rooms."""

    inventory: HubInventory
    layout: TiledFrames
    _owners: dict[str, list[InventoryClient]] = field(
        init=False, default_factory=lambda: defaultdict(list)
    )
    _shown: dict[str, set[str]] = field(
        init=False, default_factory=lambda: defaultdict(set)
    )
    _contents: dict[str, _Contents] = field(
        init=False, default_factory=lambda: defaultdict(_Contents)
    )

    def __post_init__(self) -> None:
        for client in self.inventory.clients:
            for scene in client.scenes:
                self._owners[scene].append(client)

    def _location(self, frame: Frame) -> str:
        if frame.is_docked:
            first = frame.scenes[frame.scene_order[0]]
            if first.launch_seat or FrameContents.of(frame).holds_terminal:
                return ""
        return self.layout.assigned(frame.key)

    def _frame_owners(self, frame: Frame) -> dict[str, InventoryClient]:
        return {
            c.key: c for sid in frame.scene_order for c in self._owners.get(sid, ())
        }

    def _description(self, owners: dict[str, InventoryClient]) -> str:
        if not owners:
            return (
                "No current owner" if self.inventory.available else "Owner unavailable"
            )
        names = [
            " · ".join(filter(None, (c.name or "Unnamed client", c.project)))
            for c in owners.values()
        ]
        return ", ".join(names)

    def add(self, frame: Frame) -> None:
        room = self._location(frame)
        owners = self._frame_owners(frame)
        for key in owners:
            self._shown[key].add(room)
        self._contents[room].add_frame(frame, self._description(owners))

    def _place_client(self, client: InventoryClient, room: str) -> None:
        shown = self._shown.get(client.key)
        if not shown or (room and room not in shown):
            self._contents[room].add_client(client, owns_frames=bool(shown))

    def rows(self) -> tuple[BrowserRoom, ...]:
        rooms = {room.id: room for room in self.layout.rooms()}
        for client in self.inventory.clients:
            self._place_client(client, client.room if client.room in rooms else "")
        assigned = [
            self._contents[key].row(room)
            for key, room in rooms.items()
            if key in self._contents
        ]
        return (*assigned, self._contents[""].unplaced())


@final
@dataclass(frozen=True, slots=True)
class HubConnections:
    """Read the render thread's replicas without contacting a Hub or visiting a Room."""

    addressing: AddressRendering
    scenes: SceneReplica
    layout: TiledFrames

    def _frames(self) -> dict[HubId, list[Frame]]:
        frames: dict[HubId, list[Frame]] = defaultdict(list)
        for frame in self.scenes.all_frames():
            if frame.scene_order and not self.scenes.departure.lost.any_in(frame):
                frames[frame.hub].append(frame)
        return frames

    @staticmethod
    def _label(hub: HubId, names: Counter[str]) -> str:
        label = hub.hostname.partition(".")[0]
        if names[label] > 1:
            return f"{hub.hostname} (PID {hub.pid})"
        return hub.hostname if label.isdecimal() else label

    def read(self) -> tuple[BrowserHub, ...]:
        """Group each live Hub's windows and clients without moving any of them."""
        inventories = self.addressing.inventories()
        frames = self._frames()
        names = Counter(hub.hostname.partition(".")[0] for hub in inventories)
        result: list[BrowserHub] = []
        for hub in sorted(inventories, key=lambda h: (h.hostname, h.pid)):
            inventory = inventories[hub]
            grouping = _HubRooms(inventory, self.layout)
            for frame in frames[hub]:
                grouping.add(frame)
            count = len(inventory.clients) if inventory.available else None
            result.append(
                BrowserHub(
                    hub.wire_token,
                    self._label(hub, names),
                    inventory.transport,
                    count,
                    len(frames[hub]),
                    grouping.rows(),
                )
            )
        return tuple(result)
