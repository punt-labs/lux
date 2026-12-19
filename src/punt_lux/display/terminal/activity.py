"""Terminal output activity and Display idling policy, outside the render loop."""

from __future__ import annotations

from typing import TYPE_CHECKING

from imgui_bundle import hello_imgui

from punt_lux.display.terminal.remote_pool import RemotePool
from punt_lux.display.terminal.remote_sessions import RemoteSessions

if TYPE_CHECKING:
    from punt_lux.display.handoff import Handoff


class TerminalActivity:
    """Keep the window awake while terminal output is arriving."""

    @staticmethod
    def install(handoff: Handoff) -> RemotePool:
        """Make the replicas the paint callbacks reach, fed through ``handoff``."""
        pool = RemotePool(handoff)
        RemoteSessions.install(pool)
        return pool

    @staticmethod
    def pump() -> None:
        hello_imgui.get_runner_params().fps_idling.enable_idling = (
            RemoteSessions.pump_frame().should_idle
        )

    @staticmethod
    def retain(names: frozenset[str]) -> None:
        """Release every replica whose terminal element has left the scenes."""
        RemoteSessions.retain_only(names)

    @staticmethod
    def close() -> None:
        """Release replicas and the daemon connection; the daemon keeps its programs."""
        RemoteSessions.close_all()
