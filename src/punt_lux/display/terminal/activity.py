"""Terminal output activity and Display idling policy, outside the render loop."""

from __future__ import annotations

from typing import TYPE_CHECKING

import imgui_bundle

from punt_lux.display.browser_opener import BrowserOpener
from punt_lux.display.terminal.link_gesture import LinkGesture
from punt_lux.display.terminal.remote_pools import RemotePools
from punt_lux.display.terminal.remote_sessions import RemoteSessions

if TYPE_CHECKING:
    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.handoff import Handoff
    from punt_lux.wire.model.hub_id import HubId
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey


class TerminalActivity:
    """Keep the window awake while terminal output is arriving."""

    @staticmethod
    def install(handoff: Handoff, record_error: ErrorRecorder) -> RemotePools:
        """Make the replicas the paint callbacks reach, fed through ``handoff``.

        A link clicked in one opens in the desktop browser; ``record_error``
        hears of a browser that would not open.
        """
        LinkGesture.install(BrowserOpener.desktop(record_error))
        pools = RemotePools(handoff)
        RemoteSessions.install(pools)
        return pools

    @staticmethod
    def painting(hub: HubId) -> None:
        """Take ``hub`` as the owner of every terminal painted from here on."""
        RemoteSessions.enter_scene(hub)

    @staticmethod
    def pump() -> None:
        imgui_bundle.hello_imgui.get_runner_params().fps_idling.enable_idling = (
            RemoteSessions.pump_frame().should_idle
        )

    @staticmethod
    def retain(terminals: frozenset[HubScopedKey]) -> None:
        """Release every replica whose terminal element has left the scenes."""
        RemoteSessions.retain_only(terminals)

    @staticmethod
    def close() -> None:
        """Release replicas and the daemon connection; the daemon keeps its programs."""
        RemoteSessions.close_all()
