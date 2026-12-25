"""Asking the daemon which launchers it lists, and its answer."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar, Literal, Self, cast

from punt_lux.wire.stream.control_fields import ControlError, ControlFields
from punt_lux.wire.stream.control_json import MAX_CONTROL_BYTES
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
    """The listed launchers and what is wrong with their file.

    The reply to ``LauncherListRequest``. ``problem_count`` counts every problem;
    ``problems`` carries as many of their lines as the reply has room for.
    """

    names: tuple[str, ...]
    path: str = ""  # empty when there is nothing wrong
    problem_count: int = 0
    problems: tuple[str, ...] = ()
    MAX_NAME_BYTES: ClassVar[int] = MAX_CONTROL_BYTES - 256
    MAX_LINE: ClassVar[int] = 200
    MAX_PATH: ClassVar[int] = 256

    def to_result(self) -> dict[str, object]:
        # What the names leave, after the reply's own keys.
        room = MAX_CONTROL_BYTES - 160 - self.encoded_size(self.names)
        lines: list[str] = []
        path = self.path[-self.MAX_PATH :]
        room -= self.encoded_size((path,))
        if room < 0:
            path = ""
        for problem in self.problems:
            line = problem[: self.MAX_LINE]
            room -= self.encoded_size((line,))
            if room < 0:
                break
            lines.append(line)
        return {
            "launchers": list(self.names),
            "path": path,
            "problem_count": self.problem_count,
            "problems": lines,
        }

    @staticmethod
    def encoded_size(texts: tuple[str, ...]) -> int:
        """Return the bytes ``texts`` take in a control reply."""
        return len(json.dumps(texts, ensure_ascii=False).encode())

    @classmethod
    def from_result(cls, result: Mapping[str, object]) -> Self:
        """Read the reply payload.

        Raises:
            ControlError: It is not a list of usable names with their problems.
        """
        names = cls._texts(result, "launchers")
        for name in names:
            MenuName(name, "launcher")
        path, count = result.get("path"), result.get("problem_count")
        if not isinstance(path, str) or type(count) is not int or count < 0:
            raise ControlError("launcher problems must have a path and a count")
        return cls(names, path, count, cls._texts(result, "problems"))

    @staticmethod
    def _texts(result: Mapping[str, object], key: str) -> tuple[str, ...]:
        value = result.get(key)
        if not isinstance(value, list):
            raise ControlError(f"{key} must be a list")
        items = cast("list[object]", value)
        texts = tuple(item for item in items if isinstance(item, str) and item)
        if len(texts) != len(items):
            raise ControlError(f"{key} must hold non-empty strings")
        return texts
