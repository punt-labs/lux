"""RoomsFile -- ``rooms.json``: read, and replaced atomically when rewritten."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Self, cast, final

from punt_lux.display.settings.private_file import PrivateFile
from punt_lux.kernel.home_paths import LuxHome

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

__all__ = ["RoomsFile"]


@final
class RoomsFile:
    """Own where the layout file is and how JSON goes in and out of it."""

    _file: PrivateFile
    __slots__ = ("_file",)

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._file = PrivateFile(path)
        return self

    @classmethod
    def at_home(cls) -> Self:
        """Return the file in the user's Lux directory."""
        return cls(LuxHome.resolve().root / "rooms.json")

    @property
    def path(self) -> Path:
        """Return where the file is."""
        return self._file.path

    def read(self) -> dict[str, object]:
        """Return what the file holds; a file that is missing holds nothing.

        Raises:
            OSError: the file is there and cannot be opened.
            ValueError: its content is not a UTF-8 JSON object.
        """
        try:
            held: object = json.loads(self._file.text())
        except FileNotFoundError:
            return {}
        if not isinstance(held, dict):
            msg = "not a JSON object"
            raise ValueError(msg)
        return cast("dict[str, object]", held)

    def set_aside(self) -> Path:
        """Move the file to the first free ``.unread`` name beside it; return that.

        Raises:
            OSError: the file cannot be moved.
        """
        return self._file.set_aside()

    def write(self, entries: Mapping[str, object]) -> None:
        """Replace the file with ``entries``, private to the user.

        Raises:
            OSError: the file could not be replaced; the old one is untouched.
        """
        self._file.replace(json.dumps(entries, indent=1))
