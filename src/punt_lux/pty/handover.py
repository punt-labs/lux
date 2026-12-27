"""Replace a running daemon's code with ``exec``, keeping its programs."""

from __future__ import annotations

import logging
import math
import os
import signal
import time
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.pty.handover_record import HandoverRecord
from punt_lux.pty.rehearsal import Rehearsal
from punt_lux.pty.screen_uncapturable import ScreenUncapturableError
from punt_lux.pty.stop_signals import StopSignals
from punt_lux.service.handover_files import HandoverOutcome
from punt_lux.terminal.inheritance import Inheritance

if TYPE_CHECKING:
    from punt_lux.pty.installed_build import InstalledBuild
    from punt_lux.pty.menu_process import MenuProcess
    from punt_lux.pty.server import PtyServer

logger = logging.getLogger(__name__)


@final
class Handover:
    """Rehearse, capture and ``exec``, one step per turn of the daemon's loop."""

    _server: PtyServer
    _menu: MenuProcess | None  # None: a daemon without a menu helper
    _build: InstalledBuild
    _rehearsal: Rehearsal | None  # None unless a candidate is being tried
    _unreaped: list[Rehearsal]  # told to die, not yet reaped
    _is_asked: bool
    _is_stopped: bool  # a stop wins over any hand-over
    _retry_at: float
    _give_up_at: float  # infinite until a screen first cannot be cut

    # How long output is read on for a screen to reach a point it can be cut.
    CUT_WAIT_S: ClassVar[float] = 5.0
    CUT_RETRY_S: ClassVar[float] = 0.1

    def __new__(
        cls, server: PtyServer, menu: MenuProcess | None, build: InstalledBuild
    ) -> Self:
        self = super().__new__(cls)
        self._server, self._menu, self._build = server, menu, build
        self._rehearsal, self._unreaped, self._is_asked = None, [], False
        self._is_stopped = False
        self._retry_at, self._give_up_at = 0.0, math.inf
        return self

    def ask(self) -> None:
        """Start a hand-over at the next turn; safe to call from a signal handler."""
        self._is_asked = True

    def stop(self) -> None:
        """Start no new code from here on; safe to call from a signal handler."""
        self._is_stopped = True

    @property
    def has_late_candidates(self) -> bool:
        return bool(self._unreaped)

    def close(self) -> None:
        """Give up a hand-over still being rehearsed; the daemon is stopping."""
        if self._rehearsal is not None:
            rehearsal, self._rehearsal = self._rehearsal, None
            rehearsal.abandon()

    def advance(self) -> None:
        """Take the next step; whatever fails is a refusal, never an exit."""
        self._unreaped = [late for late in self._unreaped if not late.collect()]
        try:
            self._step()
        except ScreenUncapturableError as error:
            self._try_later(error)
        except ProgrammerError:
            raise
        except Exception:  # the daemon's loop: an escape would end every program
            logger.exception("Terminal hand-over failed")
            self._refuse("the hand-over failed; see ~/.punt-labs/lux/logs/lux.log")

    def _step(self) -> None:
        if self._rehearsal is None:
            if self._is_asked and time.monotonic() >= self._retry_at:
                self._is_asked = False
                self._rehearse()
        elif self._rehearsal.is_over:
            rehearsal, self._rehearsal = self._rehearsal, None
            refusal = rehearsal.refusal()
            if not rehearsal.collect():
                self._unreaped.append(rehearsal)
            if refusal:
                self._refuse(refusal)
            else:
                self._commit()

    def _rehearse(self) -> None:
        record = HandoverRecord(self._server.record())
        try:
            self._rehearsal = Rehearsal(self._build, record)
        except OSError:
            record.close()
            logger.exception("Terminal hand-over could not be rehearsed")
            self._refuse("the new build does not start")

    def _commit(self) -> None:
        """Capture and ``exec``; return only if this code must keep serving."""
        self._server.end_finished()
        record = HandoverRecord(self._server.record())
        try:
            self._replace(record)
        finally:
            record.close()

    def _replace(self, record: HandoverRecord) -> None:
        """``exec`` the build on ``record``; put everything back if that fails.

        ``exec`` forgets a stop already handled, so one seen once signals are
        held ends the hand-over; a later one stays pending across ``exec``.
        """
        kept = (*self._server.inherited_descriptors, record.descriptor)
        held = signal.pthread_sigmask(signal.SIG_BLOCK, StopSignals.all())
        try:
            if not self._is_stopped:
                self._exec(record, kept)
        finally:
            try:
                Inheritance.withhold(kept)
            finally:
                signal.pthread_sigmask(signal.SIG_SETMASK, held)

    def _exec(self, record: HandoverRecord, kept: tuple[int, ...]) -> None:
        """Become the new build; return only if it could not be started."""
        terminals = self._server.terminals
        logger.info("Handing %d terminals to new code", len(terminals))
        # The command names these if the new code never answers.
        HandoverOutcome("pending", terminals).write()
        for handler in logging.getLogger().handlers:
            handler.flush()  # ``exec`` runs no exit hook
        Inheritance.keep(kept)
        if self._menu is not None:
            self._menu.discard()  # last: its windows stay until the next one
        argv = self._build.argv("--adopt", record.descriptor)
        try:
            os.execv(argv[0], argv)  # noqa: S606 -- our own installed build
        except OSError as error:
            logger.exception("Terminal hand-over could not start the new build")
            self._refuse(f"the new build would not start ({error.strerror})")

    def _try_later(self, error: ScreenUncapturableError) -> None:
        """Keep reading the programs for a while, then refuse."""
        now = time.monotonic()
        self._give_up_at = min(self._give_up_at, now + self.CUT_WAIT_S)
        if now >= self._give_up_at:
            self._refuse(str(error))
            return
        self._is_asked, self._retry_at = True, now + self.CUT_RETRY_S

    def _refuse(self, reason: str) -> None:
        self._give_up_at, self._is_asked = math.inf, False
        logger.error("Terminal hand-over refused: %s", reason)
        HandoverOutcome("refused", self._server.terminals, reason).write()
