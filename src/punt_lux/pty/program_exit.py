"""Notice that a session's program ended, once, and leave its screen readable."""

from __future__ import annotations

import math
import time
from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.pty.session_state import SessionState

if TYPE_CHECKING:
    from punt_lux.pty.hold_rule import HoldRule
    from punt_lux.pty.process_port import ProcessPort
    from punt_lux.pty.record_fields import RecordFields
    from punt_lux.pty.session_lifecycle import SessionLifecycle


class ProgramExit:
    """Move a session from running to exited or held when its program is gone.

    The terminal may close before the program's status can be read, or stay
    open after it because a child of the program holds it. The session still
    runs until the other follows or ``STATUS_WAIT_S`` passes. This class does
    not close the terminal before the status is known, since the hang-up would
    replace the status.
    """

    STATUS_WAIT_S: ClassVar[float] = 1.0
    # Whatever the program left set, the line must read as plain text and the
    # mouse must scroll and select: cancel a half-sent sequence, then plain
    # attributes, the ASCII character set and no mouse reporting. The screen
    # itself stays as the program left it.
    PLAIN: ClassVar[bytes] = (
        b"\x18\x1b[0m\x0f\x1b(B"
        b"\x1b[?9l\x1b[?1000l\x1b[?1001l\x1b[?1002l\x1b[?1003l"
        b"\x1b[?1005l\x1b[?1006l\x1b[?1015l\x1b[?1016l"
    )

    _process: ProcessPort
    _lifecycle: SessionLifecycle
    _rule: HoldRule
    _started: float
    _closed_at: float  # infinite while the program's terminal is open
    _status_at: float  # infinite until the program's status is known

    def __new__(
        cls, process: ProcessPort, lifecycle: SessionLifecycle, rule: HoldRule
    ) -> Self:
        self = super().__new__(cls)
        self._process, self._lifecycle, self._rule = process, lifecycle, rule
        self._started = time.monotonic()
        self._closed_at = self._status_at = math.inf
        return self

    def record(self) -> dict[str, object]:
        """Return the times a hand-over keeps; ``monotonic`` survives ``exec``."""
        return {
            "started": self._started,
            "closed_at": self._closed_at,
            "status_at": self._status_at,
        }

    def resume(self, fields: RecordFields) -> None:
        """Take back the times of a session that began before this code did."""
        self._started = fields.number("started")
        self._closed_at = fields.number("closed_at")
        self._status_at = fields.number("status_at")

    def notice(self) -> bytes:
        """Return the screen notice once the program's ending is known."""
        if self._lifecycle.state is not SessionState.RUNNING:
            return b""
        status = self._process.exit_code
        if not self._is_over(status):
            return b""
        self._process.close()  # retain the screen, not an exhausted master FD
        if status is None:  # it outlived its terminal and is hung up
            return self._end("", held=self._rule.holds_hung_up())
        alive_s = self._status_at - self._started
        never = self._process.never_started
        held = self._rule.holds(status, alive_s, never_started=never)
        # A death by signal reads as shells report it.
        shown = status if status >= 0 else 128 - status
        return self._end(f": status {shown}" if held else "", held=held)

    def _is_over(self, status: int | None) -> bool:
        """Say whether to decide now, with the output given its time to arrive."""
        now = time.monotonic()
        if status is not None:
            self._status_at = min(self._status_at, now)
        if self._process.alive:
            return now - self._status_at >= self.STATUS_WAIT_S
        self._closed_at = min(self._closed_at, now)
        return status is not None or now - self._closed_at >= self.STATUS_WAIT_S

    def _end(self, detail: str, *, held: bool) -> bytes:
        self._lifecycle.state = SessionState.HELD if held else SessionState.EXITED
        # Erase what the program had on the rest of the line's row.
        line = f"\r\n\x1b[?2026l\x1b[2m[process exited{detail}]\x1b[0m\x1b[K"
        if held:  # it takes no input, so it shows no cursor
            line += "\x1b[?25l"
        return self.PLAIN + line.encode()
