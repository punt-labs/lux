"""SavedSettings -- what the settings file is to hold, and getting it there."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.settings.save_retry import SaveRetry

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.settings.settings_file import SettingsFile

logger = logging.getLogger(__name__)

__all__ = ["SavedSettings"]


@final
class SavedSettings:
    """Lay the choices not yet saved over the file, and keep trying until it holds.

    Nothing is read or written until :meth:`open` names a file.
    """

    # The file when last read or written whole, with keys this version does not know.
    _on_disk: dict[str, object]
    _chosen: dict[str, object]  # not yet saved, and so laid over the file
    _file: SettingsFile | None  # PY-TS-14 OK: None until there is a file
    _record_error: ErrorRecorder
    _retry: SaveRetry
    __slots__ = ("_chosen", "_file", "_on_disk", "_record_error", "_retry")

    def __new__(cls, clock: Callable[[], float]) -> Self:
        self = super().__new__(cls)
        self._on_disk = {}
        self._chosen = {}
        self._file = None
        self._record_error = lambda _severity, _message, _context: None
        self._retry = SaveRetry(clock)
        return self

    def open(self, file: SettingsFile, record_error: ErrorRecorder) -> None:
        """Read ``file``, and save every later choice to it."""
        self._file = file
        self._record_error = record_error
        try:
            self._on_disk = file.read()
        except (OSError, ValueError) as exc:
            self.report(f"cannot read the settings file, using defaults ({exc})")

    def held(self) -> dict[str, object]:
        """Return the file as last seen whole, under the choices not yet saved."""
        return {**self._on_disk, **self._chosen}

    def choose(self, key: str, value: object) -> None:
        """Take on a choice made in this run, and save it."""
        self._chosen[key] = value
        self._save()

    def retry_if_due(self) -> None:
        """Try a save that failed again, once its wait is over."""
        if self._retry.is_due:
            self._save()

    def save_owed(self) -> None:
        """Try a save that failed once more now: there is no later to wait for."""
        if self._retry.is_owed:
            self._save()

    def report(self, message: str) -> None:
        """Warn the person that something is wrong with the settings file."""
        context = "" if self._file is None else str(self._file.path)
        logger.warning("%s: %s", context, message)
        self._record_error("warning", message, context)

    def _save(self) -> None:
        if self._file is None:
            return
        try:
            self._write_over(self._file)
        except OSError as exc:
            if self._retry.failed():
                self.report(
                    f"cannot save the display settings ({exc}); still trying, and "
                    "a restart before it works may bring the earlier choice back"
                )
            return
        if self._retry.succeeded():
            logger.info("display settings saved after failing")

    def _write_over(self, file: SettingsFile) -> None:
        """Lay the choices not yet saved over the file as it is now.

        A file somebody has since edited keeps the edit. One that does not parse
        is set aside, and what was last seen whole is written in its place.
        """
        try:
            self._on_disk = file.read()
        except ValueError as exc:
            unread = file.set_aside()
            # No longer on disk, so unsaved again until a write succeeds.
            self._chosen = self.held()
            self.report(f"cannot read the settings file ({exc}); moved it to {unread}")
        written = self.held()
        file.write(written)
        self._on_disk = written
        self._chosen = {}
