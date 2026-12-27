"""ColourAskers -- which of a terminal's programs asked for its colours."""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING, ClassVar, Self

if TYPE_CHECKING:
    from punt_lux.pty.process_port import ProcessPort


class ColourAskers:
    """Send the parser's replies to the program, noting who asked for colours.

    The reply shows what was asked, so no query is parsed here.
    """

    # The replies to OSC 10 (foreground) and OSC 11 (background).
    COLOUR_REPLIES: ClassVar[tuple[bytes, ...]] = (b"\x1b]10;", b"\x1b]11;")

    _process: ProcessPort
    _asked: deque[int]  # process ids, the oldest dropped first

    def __new__(cls, process: ProcessPort) -> Self:
        self = super().__new__(cls)
        self._process = process
        self._asked = deque(maxlen=64)
        return self

    @property
    def asked(self) -> tuple[int, ...]:
        """The process ids that asked for the colours, oldest first."""
        return tuple(self._asked)

    def remember(self, pids: tuple[int, ...]) -> None:
        """Take back the askers of a session that began before this code did."""
        self._asked.extend(pids)

    def reply(self, data: bytes) -> None:
        """Write the parser's reply ``data`` to the program."""
        if data.startswith(self.COLOUR_REPLIES):
            pid = self._process.foreground().pid
            if pid not in self._asked:
                self._asked.append(pid)
        self._process.write(data)

    def takes_reports(self) -> bool:
        """Whether the foreground program is a tmux that asked for the colours."""
        leader = self._process.foreground()
        return leader.is_tmux_client and leader.pid in self._asked
