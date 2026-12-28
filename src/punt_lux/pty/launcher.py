"""One named program a Lux terminal can start."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Self, cast

from punt_lux.kernel.peer_text import PeerText
from punt_lux.kernel.visibility import Visibility
from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.launcher_callback import LauncherCallback
from punt_lux.wire.stream.menu_name import MenuName


class LauncherEntryError(ValueError):
    """One ``[[launcher]]`` table cannot be used; the text says why."""


@dataclass(frozen=True, slots=True)
class Launcher:
    """A validated entry: what to run and where.

    The empty command is a plain login shell, and the empty name is the
    built-in launcher every list offers.
    """

    name: str
    command: str = ""
    cwd: str = ""  # empty is the user's home
    hosts: tuple[str, ...] = ()  # empty is every host
    folder: str = ""
    project: str = ""
    KEYS: ClassVar[frozenset[str]] = frozenset(
        {"name", "command", "cwd", "hosts", "folder", "project"}
    )
    MAX_NAME: ClassVar[int] = 59  # so ``name (16)`` fits a 64-character label
    RESERVED: ClassVar[str] = "New terminal"
    SHELL: ClassVar[Launcher]

    @classmethod
    def from_table(cls, table: object) -> Self:
        """Read one ``[[launcher]]`` table from the parsed file.

        Raises:
            LauncherEntryError: A key is unknown, a value has the wrong type, or
                the name is missing, reserved or unusable.
        """
        if not isinstance(table, Mapping):
            raise LauncherEntryError("write it as a [[launcher]] table")
        fields = cast("Mapping[str, object]", table)  # TOML keys are strings
        if "allow_runtime_launchers" in fields:
            msg = "move allow_runtime_launchers above the first [[launcher]]"
            raise LauncherEntryError(msg)
        if unknown := sorted(set(fields) - cls.KEYS):
            key = PeerText(unknown[0]).logged()
            msg = f"unknown key {key}; use name, command, cwd, hosts, folder or project"
            raise LauncherEntryError(msg)
        name, command, cwd = (cls._text(fields, k) for k in ("name", "command", "cwd"))
        cls._check_name(name)
        try:
            folder = (
                MenuName.folder(cls._text(fields, "folder"))
                if "folder" in fields
                else ""
            )
            project = cls._project(fields)
        except ControlError as error:
            raise LauncherEntryError(str(error)) from error
        return cls(name, command, cwd, cls._hosts(fields), folder, project)

    @classmethod
    def _project(cls, fields: Mapping[str, object]) -> str:
        if "project" not in fields:
            return ""
        if "folder" in fields or "cwd" in fields:
            raise LauncherEntryError(
                "project sets both menu and directory; omit folder and cwd"
            )
        path = cls._text(fields, "project")
        if path.startswith("~/"):
            path = str(Path(path).expanduser())
        return MenuName.project(path)

    @property
    def key(self) -> str:
        """Return the same destination key the menu will send on click."""
        return LauncherCallback.key(self.name, self.folder, self.project)

    def offered_on(self, host: str) -> bool:
        """Whether a machine named ``host`` lists this launcher.

        Host names are compared as the network does, without regard to case.
        """
        return not self.hosts or host.casefold() in map(str.casefold, self.hosts)

    def clashes_with(self, other: Launcher) -> bool:
        """Whether some machine would list both this launcher and ``other``."""
        if self.name != other.name or self.key != other.key:
            return False
        if not self.hosts or not other.hosts:
            return True
        return any(map(other.offered_on, self.hosts))

    def to_toml(self) -> str:
        """Return the ``[[launcher]]`` table that reads back as this launcher."""
        fields = (
            ("name", self.name),
            ("command", self.command),
            ("cwd", self.cwd),
            ("folder", self.folder),
            ("project", self.project),
        )
        lines = [f"{key} = {self._quoted(value)}" for key, value in fields if value]
        if self.hosts:
            hosts = ", ".join(map(self._quoted, self.hosts))
            lines.append(f"hosts = [{hosts}]")
        return "".join(f"{line}\n" for line in ["[[launcher]]", *lines])

    @staticmethod
    def _quoted(value: str) -> str:
        # A JSON string is a TOML basic string. What would not show is escaped
        # too, so the table says what will run.
        return "".join(
            Launcher._escaped(char) if Visibility.hides(char) else char
            for char in json.dumps(value, ensure_ascii=False)
        )

    @staticmethod
    def _escaped(char: str) -> str:
        code = ord(char)
        return f"\\u{code:04x}" if code <= 0xFFFF else f"\\U{code:08x}"

    @staticmethod
    def _hosts(table: Mapping[str, object]) -> tuple[str, ...]:
        if "hosts" not in table:
            return ()
        value = table["hosts"]
        hosts = cast("list[object]", value) if isinstance(value, list) else []
        named = tuple(host for host in hosts if isinstance(host, str) and host)
        if not named or len(named) != len(hosts):
            msg = 'hosts must name hosts, as in ["pembroke"]; remove it for every host'
            raise LauncherEntryError(msg)
        return named

    def argv(self, shell: str) -> list[str]:
        """Return the command line that runs this launcher under ``shell``.

        Login and interactive, so the program is found on the PATH the user's
        own startup files build.
        """
        if not self.command:
            return [shell, "-l"]
        return [shell, "-l", "-i", "-c", self.command]

    def directory(self, home: str) -> str:
        """Return the directory to start in; empty means no preference.

        ``~`` is ``home``, and a relative path is taken from ``home`` rather than
        from wherever the daemon happens to run.
        """
        if self.project:
            return self.project
        if not self.cwd:
            return ""
        if self.cwd == "~" or self.cwd.startswith("~/"):
            return home + self.cwd[1:]
        return str(Path(home) / self.cwd)

    @classmethod
    def _check_name(cls, name: str) -> None:
        if not name:
            raise LauncherEntryError('it has no name; add name = "..."')
        if name == cls.RESERVED:
            raise LauncherEntryError(f'"{name}" is taken; use another name')
        if len(name) > cls.MAX_NAME:
            msg = f"the name is over {cls.MAX_NAME} characters; shorten it"
            raise LauncherEntryError(msg)
        try:
            MenuName(name, "name")
        except ControlError as error:
            raise LauncherEntryError(f"{error}; use plain text") from error

    @staticmethod
    def _text(table: Mapping[str, object], key: str) -> str:
        value = table.get(key, "")
        if not isinstance(value, str) or "\0" in value:
            raise LauncherEntryError(f"{key} must be plain text in quotes")
        return value


Launcher.SHELL = Launcher("")
