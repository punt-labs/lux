"""DisplayProcess -- the Display's process: its socket, its threads, its window."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.connection_thread import ConnectionThread
from punt_lux.display.connection.owned_files import OwnedFiles
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.connection.socket_binder import SocketBinder
from punt_lux.display.connection.startup_deadline import (
    STARTUP_DEADLINE_SECONDS,
    StartupDeadline,
)
from punt_lux.display.connection.wake_gate import WakeGate
from punt_lux.display.display_log import DisplayLog
from punt_lux.display.handoff import Handoff
from punt_lux.display.process_lifecycle import ProcessLifecycle
from punt_lux.display.render_loop import RenderLoop
from punt_lux.service.display_paths import DisplayPaths

if TYPE_CHECKING:
    from punt_lux.display.connection.cross_host_leg import CrossHostLeg

logger = logging.getLogger(__name__)

__all__ = ["DisplayProcess"]


@final
class DisplayProcess:
    """Owns what lives for the whole process and the render loop's window lifecycle.

    The connection thread starts at process start, before any window exists, and
    serves every client whatever the frame rate. The render loop only paints and
    installs what the thread hands it. This class starts the thread, arms the
    startup deadline, opens the wake once GLFW is ready, ends the Display when the
    thread dies, and stops everything cleanly at shutdown.
    """

    _paths: DisplayPaths
    _test_auto_click: bool
    _cross_host: CrossHostLeg | None
    __slots__ = ("_cross_host", "_paths", "_test_auto_click")

    def __new__(
        cls,
        socket_path: str | None = None,
        *,
        test_auto_click: bool = False,
        cross_host: CrossHostLeg | None = None,  # PY-TS-14 OK: the leg is opt-in
    ) -> Self:
        self = super().__new__(cls)
        self._paths = DisplayPaths(Path(socket_path) if socket_path else None)
        self._test_auto_click = test_auto_click
        self._cross_host = cross_host
        return self

    def run(self) -> None:
        """Claim the socket, serve its clients, and paint until the window closes.

        A live display already owning the socket makes this return at once, so a
        redundant or racing spawn exits cleanly instead of flashing a second window.
        """
        listener = SocketBinder(self._paths).bind()
        if listener is None:
            return
        self._paths.write_pid()
        logger.info("Display server listening on %s", self._paths.socket_path)
        log = DisplayLog()
        wake = WakeGate()
        thread = ConnectionThread(
            listener=listener,
            handler=PeerHandler.standard(log),
            wake=wake,
            record_error=log.record_error,
            cross_host=self._cross_host,
        )
        files = OwnedFiles(
            socket_path=self._paths.socket_path, pid_path=self._paths.pid_path
        )
        deadline = StartupDeadline(seconds=STARTUP_DEADLINE_SECONDS, files=files)
        thread.start()
        deadline.arm()
        RenderLoop(
            str(self._paths.socket_path),
            test_auto_click=self._test_auto_click,
            handoff=Handoff(thread.inbox, thread.outbox, log),
            lifecycle=ProcessLifecycle(
                wake=wake, thread=thread, deadline=deadline, files=files
            ),
        ).run()
