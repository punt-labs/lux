"""The one list of launchers, and the only place a name becomes a program."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.kernel.local_host import LocalHost
from punt_lux.pty.launcher import Launcher, LauncherEntryError
from punt_lux.pty.launcher_file import FileReading, LauncherFile
from punt_lux.pty.session_refusal import SessionNotFoundError, SessionRejectedError
from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.launcher_requests import LauncherListing

if TYPE_CHECKING:
    from punt_lux.pty.record_fields import RecordFields

logger = logging.getLogger(__name__)


class LauncherCatalogue:
    """Hold the file's launchers and the added ones, and look again when asked.

    The daemon loop calls ``refresh``, which looks at most once a second.
    Everything that answers a request looks at once. Added launchers live only
    here, and only while ``allow_runtime_launchers`` is true.
    """

    INTERVAL_S: ClassVar[float] = 1.0

    _file: LauncherFile
    _clock: Callable[[], float]
    _reading: FileReading
    _looked_at: float
    _runtime: dict[str, Launcher]  # by name
    _host: str

    def __new__(
        cls,
        file: LauncherFile,
        clock: Callable[[], float] = time.monotonic,
        host: str = "",  # empty is this machine
    ) -> Self:
        self = super().__new__(cls)
        self._file, self._clock = file, clock
        self._reading = FileReading()
        self._runtime = {}
        self._host = host or LocalHost.name()
        self._look()
        return self

    @property
    def entries(self) -> tuple[Launcher, ...]:
        """The launchers offered here at the last look; reading this does not look.

        The file's come first. An added one is offered only while the file reads.
        """
        here = tuple(e for e in self._reading.entries if e.offered_on(self._host))
        if not self._reading.is_usable:
            return here
        return here + tuple(self._runtime.values())

    @property
    def problems(self) -> tuple[str, ...]:
        """What was wrong with the file at the last look."""
        return self._reading.problems

    def record(self) -> list[dict[str, object]]:
        """Return the added launchers for a hand-over; the file is read again."""
        return [
            {"name": e.name, "command": e.command, "cwd": e.cwd}
            for e in self._runtime.values()
        ]

    def resume(self, added: tuple[RecordFields, ...]) -> None:
        """List again what was added before this code started."""
        for item in added:
            name = item.text("name")
            self._runtime[name] = Launcher(name, item.text("command"), item.text("cwd"))
        self._keep_allowed()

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
        matches = [e for e in self.listing() if name in (e.name, e.key)]
        if len(matches) > 1:
            raise SessionRejectedError(
                f"ambiguous launcher {name!r}; choose a menu entry"
            )
        if matches:
            return matches[0]
        raise SessionNotFoundError(f"unknown launcher {name!r}")

    def listing(self) -> tuple[Launcher, ...]:
        """Return the listed launchers as the file stands now."""
        self._look()
        return self.entries

    def report(self) -> LauncherListing:
        """Return the names and the problems as the file stands now."""
        menu = self._file.menu(self.listing())
        added = len(self._runtime) if self._reading.is_usable else 0
        elsewhere = sum(
            not entry.offered_on(self._host) for entry in self._reading.entries
        )
        return LauncherListing(
            menu.names,
            self._file.shown_path,
            len(self.problems),
            self.problems,
            added,
            elsewhere,
            self._host,
            menu.folders,
            menu.projects,
        )

    def add(self, name: str, command: str, cwd: str = "") -> Launcher:
        """List one more launcher; adding the same one again changes nothing.

        Raises:
            SessionRejectedError: Runtime launchers are off, the file cannot be
                read, the name is taken, or the list is full.
            ControlError: The entry is not one the file could hold.
        """
        self._look()
        self._require_allowed()
        fields = {"name": name, "command": command, "cwd": cwd}
        try:
            launcher = Launcher.from_table(fields)
        except LauncherEntryError as error:
            raise ControlError(str(error)) from error
        if self._in_file(name):
            raise SessionRejectedError(self._taken(name))
        if self._runtime.get(name, launcher) != launcher:
            raise SessionRejectedError(
                f"{name!r} is already added with a different command or directory; "
                "remove it first"
            )
        listed = (*self._reading.entries, *self._runtime.values(), launcher)
        if self._file.menu(listed).listed_size > LauncherListing.MAX_NAME_BYTES:
            raise SessionRejectedError("the list is full; remove a launcher first")
        self._runtime[name] = launcher
        return launcher

    def remove(self, name: str) -> None:
        """Take an added launcher off the list.

        Raises:
            SessionRejectedError: The file lists it, runtime launchers are off,
                or the file cannot be read.
            SessionNotFoundError: Nothing added is called ``name``.
        """
        self._look()
        if self._in_file(name):
            raise SessionRejectedError(
                f"{name!r} is in {self._file.shown_path}; edit the file to remove it"
            )
        self._require_allowed()
        if self._runtime.pop(name, None) is None:
            raise SessionNotFoundError(f"no added launcher is called {name!r}")

    def _keep_allowed(self) -> None:
        """Drop the added launchers the file as last read no longer allows."""
        # A file that cannot be read says nothing about the switch.
        if self._reading.is_usable:
            self._runtime = {
                name: launcher
                for name, launcher in self._runtime.items()
                if self._reading.allows_runtime and not self._in_file(name)
            }

    def _in_file(self, name: str) -> bool:
        return any(entry.name == name for entry in self._reading.entries)

    def _taken(self, name: str) -> str:
        """Say why the file's ``name`` cannot be added."""
        path = self._file.shown_path
        if any(entry.name == name for entry in self.entries):
            return (
                f"{name!r} is already in {path}; "
                "edit the file to change it, or use another name"
            )
        return (
            f"{name!r} is in {path} for another host; "
            "edit the file, or use another name"
        )

    def _require_allowed(self) -> None:
        path = self._file.shown_path
        if not self._reading.is_usable:
            raise SessionRejectedError(
                f"{path} cannot be used ({self.problems[0]}); fix it, then try again"
            )
        if not self._reading.allows_runtime:
            # A misplaced or mistyped switch is not one the user left off.
            for problem in self.problems:
                if "allow_runtime_launchers" in problem:
                    raise SessionRejectedError(f"{path}: {problem}")
            raise SessionRejectedError(
                "runtime launchers are off; "
                f"set allow_runtime_launchers = true in {path}"
            )

    def _look(self) -> None:
        self._looked_at = self._clock()
        reading = self._file.read(self._reading)
        if reading is self._reading:
            return
        self._reading = reading
        self._keep_allowed()
        for problem in reading.problems:
            logger.warning("%s: %s", self._file.path, problem)
