"""The one list of launchers, and the only place a name becomes a program."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import ClassVar, Self

from punt_lux.pty.launcher import Launcher
from punt_lux.pty.launcher_file import FileReading, LauncherFile
from punt_lux.pty.session_refusal import SessionNotFoundError
from punt_lux.wire.stream.launcher_requests import LauncherListing

logger = logging.getLogger(__name__)


class LauncherCatalogue:
    """Hold what the file last listed and look again when asked.

    The daemon loop calls ``refresh``, which looks at most once a second.
    Everything that answers a request looks at once.
    """

    INTERVAL_S: ClassVar[float] = 1.0

    _file: LauncherFile
    _clock: Callable[[], float]
    _reading: FileReading
    _looked_at: float

    def __new__(
        cls, file: LauncherFile, clock: Callable[[], float] = time.monotonic
    ) -> Self:
        self = super().__new__(cls)
        self._file, self._clock = file, clock
        self._reading = FileReading()
        self._look()
        return self

    @property
    def entries(self) -> tuple[Launcher, ...]:
        """The launchers of the last look; reading this does not look."""
        return self._reading.entries

    @property
    def problems(self) -> tuple[str, ...]:
        """What was wrong with the file at the last look."""
        return self._reading.problems

    def refresh(self) -> None:
        """Look at the file if the last look is a second old."""
        if self._clock() - self._looked_at >= self.INTERVAL_S:
            self._look()

    def resolve(self, name: str) -> Launcher:
        """Return the launcher ``name``; the empty name is the login shell.

        Raises:
            SessionNotFoundError: Nothing lists ``name``.
        """
        if not name:
            return Launcher.SHELL
        for entry in self.listing():
            if entry.name == name:
                return entry
        raise SessionNotFoundError(f"unknown launcher {name!r}")

    def listing(self) -> tuple[Launcher, ...]:
        """Return the listed launchers as the file stands now."""
        self._look()
        return self._reading.entries

    def report(self) -> LauncherListing:
        """Return the names and the problems as the file stands now."""
        names = tuple(entry.name for entry in self.listing())
        if not self.problems:
            return LauncherListing(names)
        return LauncherListing(
            names, self._file.shown_path, len(self.problems), self.problems
        )

    def _look(self) -> None:
        self._looked_at = self._clock()
        reading = self._file.read(self._reading)
        if reading is self._reading:
            return
        self._reading = reading
        for problem in reading.problems:
            logger.warning("%s: %s", self._file.path, problem)
