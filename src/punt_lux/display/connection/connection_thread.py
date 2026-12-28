"""ConnectionThread -- the only thread that reads or writes a client socket."""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.arrivals import ConnectionsFailed
from punt_lux.display.connection.connection_loop import ConnectionLoop
from punt_lux.display.connection.cross_host_leg import CrossHostLeg
from punt_lux.display.connection.inbox import Inbox
from punt_lux.display.connection.loop_waker import LoopWaker
from punt_lux.display.connection.no_cross_host_leg import NoCrossHostLeg
from punt_lux.display.connection.outbound import Stop
from punt_lux.display.connection.outbox import Outbox
from punt_lux.display.connection.terminal_links import TerminalLinks

if TYPE_CHECKING:
    import socket

    from punt_lux.display.connection.frame_handler import FrameHandler
    from punt_lux.display.connection.wake_gate import WakeGate
    from punt_lux.display.cross_host_pump import CrossHostPump
    from punt_lux.display.display_log import ErrorRecorder

logger = logging.getLogger(__name__)

__all__ = ["ConnectionThread"]

# The bound hub/liveness.py gives a join; a wedged thread is a daemon and dies
# with the process, so the bound only limits how long shutdown waits.
STOP_JOIN_SECONDS = 3.0


@final
class ConnectionThread:
    """Serves the Display's clients on a daemon thread, apart from rendering.

    The render thread sees two queues: ``inbox`` (decoded arrivals, drained at
    the top of each frame) and ``outbox`` (replies and interactions to send). A
    unexpected exception on this thread is posted as ``ConnectionsFailed`` and
    the thread ends, so a deaf Display ends instead of idling.
    """

    _inbox: Inbox
    _outbox: Outbox
    _waker: LoopWaker
    _loop: ConnectionLoop
    _wake: WakeGate
    _thread: threading.Thread
    __slots__ = ("_inbox", "_loop", "_outbox", "_thread", "_wake", "_waker")

    def __new__(
        cls,
        *,
        listener: socket.socket,
        handler: FrameHandler,
        wake: WakeGate,
        record_error: ErrorRecorder,
        cross_host: CrossHostPump | None = None,  # PY-TS-14 OK: the leg is opt-in
    ) -> Self:
        self = super().__new__(cls)
        self._wake = wake
        self._waker = LoopWaker()
        self._inbox = Inbox(wake)
        self._outbox = Outbox(self._waker.poke)
        self._loop = ConnectionLoop(
            listener=listener,
            handler=handler,
            inbox=self._inbox,
            outbox=self._outbox,
            waker=self._waker,
            record_error=record_error,
            cross_host=(
                NoCrossHostLeg() if cross_host is None else CrossHostLeg(cross_host)
            ),
            terminal=TerminalLinks(
                self._inbox,
                lambda hub: handler.generation_for_hub(hub.wire_token) is not None,
            ),
        )
        self._thread = threading.Thread(
            target=self._run, name="lux-display-connections", daemon=True
        )
        return self

    @property
    def inbox(self) -> Inbox:
        """What the connection thread has handed the render thread."""
        return self._inbox

    @property
    def outbox(self) -> Outbox:
        """Where the render thread posts what the connection thread must send."""
        return self._outbox

    @property
    def is_alive(self) -> bool:
        """Whether the thread is running."""
        return self._thread.is_alive()

    def start(self) -> None:
        """Start serving; the listener must already be bound and listening."""
        self._thread.start()

    def stop(self, timeout: float = STOP_JOIN_SECONDS) -> bool:
        """Stop serving and wait up to ``timeout``; return whether it ended.

        Closes the wake gate first so nothing wakes a window that is going away,
        then posts ``Stop``. The thread closes every client socket on its way
        out. The listener belongs to the caller, who closes it if this returns
        ``False``.
        """
        self._wake.close()
        self._outbox.post(Stop())
        self._thread.join(timeout)
        if self._thread.is_alive():
            logger.error("the connection thread did not stop within %.1f s", timeout)
            return False
        self._waker.close()
        return True

    def _run(self) -> None:
        try:
            self._loop.run()
        except Exception as exc:
            logger.exception("the connection thread failed and is ending")
            self._inbox.post(
                ConnectionsFailed(exc)
            )  # the render thread ends the Display
            raise
