"""The allowlisted facts about one connection sent only to its Hub's Display."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self, TypeGuard, final


def _is_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def _is_row(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def _scene_ids(value: object) -> TypeGuard[list[str]]:
    return _is_list(value) and all(isinstance(item, str) for item in value)


@final
@dataclass(frozen=True, slots=True)
class InventoryClient:
    """Identify a live client and the scenes it owns, including an empty set."""

    key: str
    name: str
    project: str
    room: str
    scenes: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        """Encode only the fields used by the connections browser."""
        return {
            "key": self.key,
            "name": self.name,
            "project": self.project,
            "room": self.room,
            "scenes": list(self.scenes),
        }

    @classmethod
    def from_dict(cls, value: object) -> Self:
        """Reject invalid rows before they reach the render thread."""
        if not _is_row(value):
            raise ValueError("invalid inventory row")
        match value:
            case {
                "key": str(key),
                "name": str(name),
                "project": str(project),
                "room": str(room),
                "scenes": scenes,
            } if key and _scene_ids(scenes):
                return cls(key, name, project, room, tuple(scenes))
            case _:
                raise ValueError("invalid inventory client")

    @classmethod
    def decode_all(cls, rows: object) -> tuple[Self, ...]:
        """Require one complete list with unique connection keys."""
        if not _is_list(rows):
            raise ValueError("invalid inventory")
        clients = tuple(cls.from_dict(row) for row in rows)
        if len({client.key for client in clients}) != len(clients):
            raise ValueError("duplicate inventory client")
        return clients
