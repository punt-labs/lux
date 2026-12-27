"""A session's names, and the watch on the program that gives it one."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Self, final

from punt_lux.pty.local_host import LocalHost
from punt_lux.pty.name_follower import NameFollower
from punt_lux.pty.program_title import ProgramTitle
from punt_lux.pty.session_name import SessionName

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.pty.process_port import ProcessPort
    from punt_lux.pty.record_fields import RecordFields
    from punt_lux.terminal.ffi_terminal import TerminalIO


@final
class ProgramWatch:
    """Watch a session's process for the name it should follow."""

    _process: ProcessPort
    _naming: SessionName
    _follower: NameFollower
    _is_titled: bool  # a title was set since the last feed was taken in

    def __new__(
        cls,
        process: ProcessPort,
        naming: SessionName,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        self = super().__new__(cls)
        self._process, self._naming = process, naming
        self._follower = NameFollower(clock, process.pid, LocalHost.here())
        self._is_titled = False
        return self

    def record(self) -> dict[str, object]:
        """Return the names and the follower, for a hand-over."""
        return {"names": self._naming.record(), "follower": self._follower.record()}

    @classmethod
    def from_record(cls, process: ProcessPort, fields: RecordFields) -> Self:
        """Resume watching ``process`` under the names a hand-over record holds."""
        self = cls(process, SessionName.from_record(fields.child("names")))
        self._follower.resume(fields.child("follower"))
        return self

    @property
    def naming(self) -> SessionName:
        """The names the session holds."""
        return self._naming

    def note_title(self) -> None:
        """Note that the parser met a title; safe to call from inside it."""
        self._is_titled = True

    def fed(self, term: TerminalIO) -> None:
        """Credit a title set by the last feed of ``term`` to whoever leads now."""
        if self._is_titled and not self._naming.is_launchers:
            leader = self._process.foreground()
            self._follower.titled(leader, ProgramTitle(term.title))
        self._is_titled = False

    def name(self) -> str:
        """Look at the leader; return the name to follow, empty for none."""
        if self._naming.is_launchers:
            return ""
        self._follower.observe(self._process.foreground())
        return self._follower.current()
