"""Proof, before anything stops, that the installed build can take over."""

from __future__ import annotations

import logging
import os
import signal
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.pty.child import ChildLifetime

if TYPE_CHECKING:
    from punt_lux.pty.handover_record import HandoverRecord
    from punt_lux.pty.installed_build import InstalledBuild

logger = logging.getLogger(__name__)


@final
class Rehearsal:
    """Run the candidate on a record while the running daemon keeps serving."""

    TIMEOUT_S: ClassVar[float] = 20.0
    # Starts the one line of a candidate's stderr that a person is shown.
    SAYS: ClassVar[str] = "refused: "

    _child: ChildLifetime
    _errors: int  # the candidate's stderr, in an unlinked file
    _record: HandoverRecord
    _deadline: float

    def __new__(cls, build: InstalledBuild, record: HandoverRecord) -> Self:
        self = super().__new__(cls)
        self._record = record
        self._errors, name = tempfile.mkstemp()
        try:
            Path(name).unlink()
            # The record goes over as the candidate's stdin, so it needs no
            # descriptor of ours to be inheritable.
            argv = build.argv("--rehearse", 0)
            actions = (
                (os.POSIX_SPAWN_DUP2, record.descriptor, 0),
                (os.POSIX_SPAWN_OPEN, 1, os.devnull, os.O_WRONLY, 0),
                (os.POSIX_SPAWN_DUP2, self._errors, 2),
            )
            pid = os.posix_spawn(argv[0], argv, dict(os.environ), file_actions=actions)
        except BaseException:
            os.close(self._errors)
            raise
        self._child = ChildLifetime(pid)
        self._deadline = time.monotonic() + cls.TIMEOUT_S
        return self

    @property
    def is_over(self) -> bool:
        return self._child.poll() or time.monotonic() >= self._deadline

    def refusal(self) -> str:
        """Return why the build failed, empty if it passed; never blocks.

        A candidate still running is told to die and left for ``collect``.
        """
        self._record.close()
        with os.fdopen(self._errors, "rb") as stream:
            stream.seek(0)
            said = stream.read().decode("utf-8", "replace").strip()
        if not self._child.poll():
            os.kill(self._child.pid, signal.SIGKILL)
            return f"the new build did not answer within {self.TIMEOUT_S:.0f} s"
        if (status := self._child.exit_code) == 0:
            return ""
        logger.error("Candidate build ended with status %s: %s", status, said)
        last = said.splitlines()[-1] if said else ""
        if last.startswith(self.SAYS):
            return last.removeprefix(self.SAYS)
        if "unrecognized arguments: --rehearse" in said:
            return "the new build is too old to take over"
        return "the new build does not start"

    def abandon(self) -> None:
        """End a candidate whose answer no one will read."""
        self._record.close()
        os.close(self._errors)
        try:
            self._child.kill()
        except TimeoutError:
            logger.exception("Candidate build outlived the daemon that started it")

    def collect(self) -> bool:
        """Reap a candidate that was told to die; return whether it is gone."""
        return self._child.poll()
