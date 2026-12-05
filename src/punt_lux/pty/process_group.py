"""The process group a terminal leader heads, signalled during shutdown."""

from __future__ import annotations

import logging
import os
import signal
import time
from typing import Self

from punt_lux.pty.leader_status import LeaderStatus

logger = logging.getLogger(__name__)

# How long a refused group signal may wait for the leader's exit to show. Idle,
# it shows within milliseconds; on a loaded machine it has taken longer than 0.1 s.
# The wait costs this long only when the refusal is genuine.
_EXIT_VISIBLE_S = 1.0


class ProcessGroup:
    """Send each shutdown signal to the group; tolerate the refusals exit causes."""

    _pgid: int
    _leader: LeaderStatus
    _wait_spent: bool  # a full wait already ended with the leader still running

    def __new__(cls, pgid: int, leader: LeaderStatus) -> Self:
        self = super().__new__(cls)
        self._pgid = pgid
        self._leader = leader
        self._wait_spent = False
        return self

    def signal(self, sig: signal.Signals, until: float | None = None) -> None:
        """Signal every member of the group.

        ``until`` is a ``time.monotonic`` deadline the caller must keep: a refused
        signal never waits past it for the leader's exit to show.

        A missing group and a refusal after the leader exited are routine and
        never stop a later signal: neither proves no member remains.

        Raises:
            PermissionError: the kernel refused the signal while the leader
                was still running.
        """
        try:
            os.killpg(self._pgid, sig)
        except ProcessLookupError:
            return
        except PermissionError:
            # macOS refuses killpg once the leader is an unreaped zombie, even
            # with no member left to receive it.
            if not self._leader_exit_visible(until):
                raise
            logger.debug(
                "process group %d: killpg(%s) refused with EPERM after the "
                "leader exited (exit code %s)",
                self._pgid,
                sig.name,
                self._leader.exit_code,
            )

    def _leader_exit_visible(self, until: float | None) -> bool:
        """Wait briefly for a dying leader's exit to show to waitid.

        The kernel refuses a group signal (EPERM) a few milliseconds before
        waitid reports the exit of a leader it is tearing down. A leader whose
        exit did not show within a full wait is stuck, not dying: the wait is
        paid once per group, so a signal on every poll tick does not stall.
        """
        if self._wait_spent:
            return self._leader.exited()
        deadline = time.monotonic() + _EXIT_VISIBLE_S
        if until is not None:
            deadline = min(deadline, until)
        while not self._leader.exited():
            if time.monotonic() >= deadline:
                self._wait_spent = True
                return False
            time.sleep(0.002)
        return True
