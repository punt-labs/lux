"""Asking the daemon which launchers it lists, and its answer."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar, Literal, Self, cast

from punt_lux.wire.stream.control_fields import ControlError, ControlFields
from punt_lux.wire.stream.control_json import MAX_CONTROL_BYTES
from punt_lux.wire.stream.launcher_callback import LauncherCallback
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
    """The listed launchers, their file and what is wrong with it.

    The reply to ``LauncherListRequest``. ``problem_count`` counts every problem;
    ``problems`` carries as many of their lines as the reply has room for.
    """

    names: tuple[str, ...]
    path: str = ""  # empty when the reply has no room for it
    problem_count: int = 0
    problems: tuple[str, ...] = ()
    added_count: int = 0  # how many of the last names were added at runtime
    elsewhere_count: int = 0  # file entries that ``hosts`` leaves out here
    host: str = ""  # the machine listing; sent only when entries are left out
    folders: tuple[str, ...] = ()  # parallel to names, trailing defaults omitted
    projects: tuple[str, ...] = ()
    MAX_NAME_BYTES: ClassVar[int] = MAX_CONTROL_BYTES - 256
    MAX_LINE: ClassVar[int] = 200
    MAX_PATH: ClassVar[int] = 256

    def to_result(self) -> dict[str, object]:
        # What the names leave, after the reply's own keys.
        room = MAX_CONTROL_BYTES - 192 - self.listed_size
        lines: list[str] = []
        elsewhere: dict[str, object] = {}
        if self.elsewhere_count:
            elsewhere = {
                "elsewhere_count": self.elsewhere_count,
                "host": self.host[: self.MAX_LINE],
            }
            room -= len(json.dumps(elsewhere).encode())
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
            **self._locations(),
            "path": path,
            "problem_count": self.problem_count,
            "problems": lines,
            "added_count": self.added_count,
            **elsewhere,
        }

    def _locations(self) -> dict[str, list[str]]:
        locations = {"folders": self.folders, "projects": self.projects}
        return {k: list(v) for k, v in locations.items() if v}

    def folder(self, index: int) -> str:
        """Return the service folder override at this position, if any."""
        return self.folders[index] if index < len(self.folders) else ""

    def project(self, index: int) -> str:
        """Return the checkout at this position, if any."""
        return self.projects[index] if index < len(self.projects) else ""

    def key(self, index: int) -> str:
        """Return the unambiguous key for a named menu action."""
        return LauncherCallback.key(
            self.names[index], self.folder(index), self.project(index)
        )

    @property
    def listed_size(self) -> int:
        """Budget the optional folders together with their names."""
        extra = len(json.dumps(self._locations(), ensure_ascii=False).encode()) - 2
        return self.encoded_size(self.names) + extra

    @property
    def added(self) -> tuple[str, ...]:
        """The names added at runtime, which ``remove`` can take off."""
        return self.names[len(self.names) - self.added_count :]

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
        path, count = cls._diagnostics(result)
        added = result.get("added_count")
        if type(added) is not int or not 0 <= added <= len(names):
            raise ControlError("added_count must count some of the launchers")
        elsewhere, host = result.get("elsewhere_count", 0), result.get("host", "")
        if type(elsewhere) is not int or elsewhere < 0 or not isinstance(host, str):
            raise ControlError("launchers elsewhere must have a count and a host")
        problems = cls._texts(result, "problems")
        folders, projects = cls._placements(result, len(names) - added)
        return cls(
            names, path, count, problems, added, elsewhere, host, folders, projects
        )

    @classmethod
    def _placements(
        cls, result: Mapping[str, object], count: int
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        folders = cls._locations_for(result, "folders", count)
        projects = cls._locations_for(result, "projects", count)
        if any(
            folder and project
            for folder, project in zip(folders, projects, strict=False)
        ):
            raise ControlError("a launcher cannot have both a folder and a project")
        return folders, projects

    @staticmethod
    def _diagnostics(result: Mapping[str, object]) -> tuple[str, int]:
        path, count = result.get("path"), result.get("problem_count")
        if not isinstance(path, str) or type(count) is not int or count < 0:
            raise ControlError("launcher problems must have a path and a count")
        return path, count

    @staticmethod
    def _locations_for(
        result: Mapping[str, object], key: str, count: int
    ) -> tuple[str, ...]:
        raw = result.get(key, [])
        if not isinstance(raw, list) or len(cast("list[object]", raw)) > count:
            raise ControlError(f"{key} must correspond to file launchers")
        validate = MenuName.folder if key == "folders" else MenuName.project
        locations: list[str] = []
        for item in cast("list[object]", raw):
            if not isinstance(item, str):
                raise ControlError(f"{key} must contain text")
            locations.append(validate(item) if item else "")
        return tuple(locations)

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
