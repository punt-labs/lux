"""Whether the person wants Files, kept apart from whether it is running."""

from __future__ import annotations

from pathlib import Path
from typing import Self, final

from punt_lux.kernel.home_paths import LuxHome

__all__ = ["FilesChoice"]


@final
class FilesChoice:
    """Remember an uninstall, so that an upgrade does not undo it.

    Only the person's own uninstall is recorded; a missing file means wanted.
    """

    _home: LuxHome
    __slots__ = ("_home",)

    def __new__(cls, home: LuxHome) -> Self:
        """Keep the choice under ``home``; nothing is read or created yet."""
        self = super().__new__(cls)
        self._home = home
        return self

    @property
    def path(self) -> Path:
        """Return the file whose presence means the person uninstalled Files."""
        return self._home.root / "files.off"

    @property
    def is_off(self) -> bool:
        """Return whether the person uninstalled Files."""
        return self.path.is_file()

    def turn_off(self) -> None:
        """Record the uninstall.

        Raises:
            OSError: the choice cannot be saved.
        """
        self._home.prepare_root()
        self.path.touch()

    def turn_on(self) -> None:
        """Forget an earlier uninstall.

        Raises:
            OSError: the record cannot be removed.
        """
        self.path.unlink(missing_ok=True)
