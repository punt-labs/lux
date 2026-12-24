"""One named program a Lux terminal can start."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Self, cast

from punt_lux.wire.stream.control_fields import ControlError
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
    KEYS: ClassVar[frozenset[str]] = frozenset({"name", "command", "cwd"})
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
            raise LauncherEntryError("not a table")
        fields = cast("Mapping[str, object]", table)  # TOML keys are strings
        if unknown := sorted(set(fields) - cls.KEYS):
            raise LauncherEntryError(f"unknown key {unknown[0]!r}")
        name, command, cwd = (cls._text(fields, k) for k in ("name", "command", "cwd"))
        cls._check_name(name)
        return cls(name, command, cwd)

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
        if not self.cwd:
            return ""
        if self.cwd == "~" or self.cwd.startswith("~/"):
            return home + self.cwd[1:]
        return str(Path(home) / self.cwd)

    @classmethod
    def _check_name(cls, name: str) -> None:
        if not name or name == cls.RESERVED:
            raise LauncherEntryError(f"name {name!r} is reserved")
        if len(name) > cls.MAX_NAME:
            raise LauncherEntryError(f"name is longer than {cls.MAX_NAME}")
        try:
            MenuName(name, "name")
        except ControlError as error:
            raise LauncherEntryError(str(error)) from error

    @staticmethod
    def _text(table: Mapping[str, object], key: str) -> str:
        value = table.get(key, "")
        if not isinstance(value, str) or "\0" in value:
            raise LauncherEntryError(f"{key} must be a string without NUL")
        return value


Launcher.SHELL = Launcher("")
