"""Path clicks waiting their turn, one lookup at a time for each terminal.

Each click in flight has its own thread, one at a time for a terminal, so one
that is slow never holds up another. Behind the one in flight waits at most the newest
click, when it names a different path.
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, Self, final

from punt_lux.kernel.programmer_error import ProgrammerError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.path_clicks import PathClick

__all__ = ["ClickQueue"]

logger = logging.getLogger(__name__)

# A provider takes eight requests at once; leave room for agents' own.
_TERMINALS = 4


@final
class ClickQueue:
    """Run clicks on daemon threads, bounded by terminal and in number."""

    _run: Callable[[PathClick], None]
    _refuse: Callable[[PathClick], None]
    _lock: threading.Lock
    # By session: the click in flight, then the newest one waiting behind it.
    _busy: dict[str, list[PathClick]]
    __slots__ = ("_busy", "_lock", "_refuse", "_run")

    def __new__(
        cls,
        run: Callable[[PathClick], None],
        refuse: Callable[[PathClick], None],
    ) -> Self:
        self = super().__new__(cls)
        self._run, self._refuse = run, refuse
        self._lock = threading.Lock()
        self._busy = {}
        return self

    def open(self, click: PathClick) -> None:
        """Queue the click and return at once."""
        with self._lock:
            queued = self._busy.get(click.session)
            if queued is not None:
                # Only the newest wish waits, so it is what ends up open; asking
                # again for the one in flight leaves nothing to run after it.
                queued[1:] = [] if click.path == queued[0].path else [click]
                return
            if len(self._busy) >= _TERMINALS:
                self._start(self._attempt, self._refuse, click)
                return
            self._busy[click.session] = [click]
        self._start(self._drain, click.session)

    @staticmethod
    def _start(target: Callable[..., None], *args: object) -> None:
        # Daemon threads: stopping the Hub never waits for a slow provider.
        threading.Thread(
            target=target, args=args, name="terminal-path", daemon=True
        ).start()

    def _drain(self, session: str) -> None:
        with self._lock:
            click = self._busy[session][0]
        try:
            self._attempt(self._run, click)
        finally:
            # A programmer error ends this thread, never the terminal's turns.
            self._give_back(session)

    def _give_back(self, session: str) -> None:
        """End the turn of the click in flight and start the one waiting."""
        with self._lock:
            del self._busy[session][0]
            if not self._busy[session]:
                del self._busy[session]
                return
        self._start(self._drain, session)

    @staticmethod
    def _attempt(action: Callable[[PathClick], None], click: PathClick) -> None:
        try:
            action(click)
        except ProgrammerError:
            raise
        except Exception as error:
            # The top of this thread. Its message may quote the path.
            logger.warning("terminal path click failed: %s", type(error).__name__)
            logger.debug("terminal path click failed", exc_info=True)
