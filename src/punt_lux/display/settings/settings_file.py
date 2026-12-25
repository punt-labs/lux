"""SettingsFile -- ``display.toml``: read, and replaced atomically when rewritten."""

from __future__ import annotations

import itertools
import os
import tempfile
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.settings.toml_table import TomlTable
from punt_lux.kernel.home_paths import LuxHome

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["SettingsFile"]


@final
class SettingsFile:
    """Own where the settings file is, how it is read and how it is written.

    A file that does not parse can be set aside before it is written over, so
    nothing the person typed into it is lost.
    """

    _path: Path
    __slots__ = ("_path",)

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._path = path
        return self

    @classmethod
    def at_home(cls) -> Self:
        """Return the file in the user's Lux directory."""
        return cls(LuxHome.resolve().root / "display.toml")

    @property
    def path(self) -> Path:
        """Return where the file is."""
        return self._path

    def read(self) -> dict[str, object]:
        """Return what the file holds; a file that is missing holds nothing.

        Raises:
            OSError: the file is there and cannot be opened.
            ValueError: its content is not UTF-8 TOML.
        """
        try:
            return tomllib.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}

    def set_aside(self) -> Path:
        """Move the file to the first free ``.unread`` name beside it; return that.

        Raises:
            OSError: the file cannot be moved.
        """
        name = f"{self._path.name}.unread"
        names = itertools.chain([name], (f"{name}.{n}" for n in itertools.count(1)))
        free = next(p for n in names if not (p := self._path.with_name(n)).exists())
        return self._path.replace(free)

    def write(self, entries: Mapping[str, object]) -> None:
        """Replace the file with ``entries``, private to the user.

        Raises:
            OSError: the file could not be replaced; the old one is untouched.
        """
        self._path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # mkstemp creates the file readable and writable by this user only.
        handle, name = tempfile.mkstemp(
            prefix=f".{self._path.name}.", dir=self._path.parent
        )
        temporary = Path(name)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                out.write(TomlTable(entries).text())
                out.flush()
                os.fsync(out.fileno())
            temporary.replace(self._path)
        finally:
            temporary.unlink(missing_ok=True)
