"""Asking the daemon to add or remove a runtime launcher."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar, Literal, Self

from punt_lux.wire.stream.control_fields import ControlFields


@dataclass(frozen=True, slots=True)
class LauncherAddRequest:
    """List one more launcher until the daemon stops. It starts nothing."""

    request_id: int
    name: str
    command: str
    cwd: str = ""  # empty is the user's home
    OP: ClassVar[Literal["launcher_add"]] = "launcher_add"

    def __post_init__(self) -> None:
        self._validate(self.to_dict())

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.request_id,
            "op": self.OP,
            "name": self.name,
            "command": self.command,
            "cwd": self.cwd,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Self:
        fields = cls._validate(raw)
        return cls(
            fields.request_id(),
            fields.text("name"),
            fields.text("command"),
            fields.text("cwd"),
        )

    @classmethod
    def _validate(cls, raw: Mapping[str, object]) -> ControlFields:
        fields = ControlFields(raw)
        fields.shape(cls.OP, frozenset({"id", "op", "name", "command", "cwd"}))
        fields.request_id()
        for key in ("name", "command", "cwd"):
            fields.text(key)
        return fields


@dataclass(frozen=True, slots=True)
class LauncherRemoveRequest:
    """Take one added launcher off the list."""

    request_id: int
    name: str
    OP: ClassVar[Literal["launcher_remove"]] = "launcher_remove"

    def __post_init__(self) -> None:
        self._validate(self.to_dict())

    def to_dict(self) -> dict[str, object]:
        return {"id": self.request_id, "op": self.OP, "name": self.name}

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Self:
        fields = cls._validate(raw)
        return cls(fields.request_id(), fields.text("name"))

    @classmethod
    def _validate(cls, raw: Mapping[str, object]) -> ControlFields:
        fields = ControlFields(raw)
        fields.shape(cls.OP, frozenset({"id", "op", "name"}))
        fields.request_id()
        fields.text("name")
        return fields
