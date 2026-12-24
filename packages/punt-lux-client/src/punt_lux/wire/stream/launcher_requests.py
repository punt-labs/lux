"""Asking the daemon which launchers it lists, and its answer."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar, Literal, Self, cast

from punt_lux.wire.stream.control_fields import ControlError, ControlFields
from punt_lux.wire.stream.menu_name import MenuName


@dataclass(frozen=True, slots=True)
class LauncherListRequest:
    """List the launchers without starting a program."""

    request_id: int
    OP: ClassVar[Literal["launcher_ls"]] = "launcher_ls"

    def __post_init__(self) -> None:
        self._validate(self.to_dict())

    def to_dict(self) -> dict[str, object]:
        return {"id": self.request_id, "op": self.OP}

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Self:
        return cls(cls._validate(raw).request_id())

    @classmethod
    def _validate(cls, raw: Mapping[str, object]) -> ControlFields:
        fields = ControlFields(raw)
        fields.shape(cls.OP, frozenset({"id", "op"}))
        fields.request_id()
        return fields


@dataclass(frozen=True, slots=True)
class LauncherListing:
    """The names of the listed launchers: the reply to ``LauncherListRequest``."""

    names: tuple[str, ...]

    def to_result(self) -> dict[str, object]:
        return {"launchers": list(self.names)}

    @classmethod
    def from_result(cls, result: Mapping[str, object]) -> Self:
        """Read the reply payload.

        Raises:
            ControlError: It is not a list of usable names.
        """
        names = result.get("launchers")
        if not isinstance(names, list):
            raise ControlError("launchers must be a list")
        items = cast("list[object]", names)
        usable = [n for n in items if isinstance(n, str) and n]
        if len(usable) != len(items):
            raise ControlError("a launcher name must be a non-empty string")
        for name in usable:
            MenuName(name, "launcher")
        return cls(tuple(usable))
