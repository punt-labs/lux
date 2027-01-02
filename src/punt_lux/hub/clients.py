"""Connection registry: owns the lazy DisplayLink and reconnect policy.

Owns one ``DisplayLink`` and its connect/reconnect lock. The peripheral
composition registers this Display-specific endpoint once per process.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.display_link import DisplayLink
from punt_lux.hub.handshake_connector import HandshakeConnector
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.hub.hub_store_factory import hub_display
from punt_lux.hub.null_dirty_marker import NullDirtyMarker
from punt_lux.hub.reconnect_signal import ReconnectSignal

if TYPE_CHECKING:
    from punt_lux.hub.death_queue import DeathQueue
    from punt_lux.hub.dial_ref import DialRef
    from punt_lux.hub.display_dialer import DisplayDialer
    from punt_lux.hub.display_requests import DisplayRequests
    from punt_lux.hub.display_writer import WriteSeat
    from punt_lux.hub.handshake_outcome import HandshakeResult
    from punt_lux.hub.mesh.roster_handoff import RosterSession
    from punt_lux.hub.replicator_ports import DirtyMarker

__all__ = ["ClientRegistry"]

# What luxd calls itself on the one socket connection it holds to the display.
_DISPLAY_CLIENT_NAME = "lux-mcp"


@final
class _DisplayRoute:
    """Choose the process dialer without replacing the link's reserved writer."""

    _local: HandshakeConnector
    _remote: DisplayDialer | None
    __slots__ = ("_local", "_remote")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._local = HandshakeConnector(
            name=_DISPLAY_CLIENT_NAME, kind="hub", auto_spawn=False
        )
        self._remote = None
        return self

    def use_remote(self, dialer: DisplayDialer) -> None:
        self._remote = dialer

    @property
    def is_remote(self) -> bool:
        return self._remote is not None

    def dial(self, connect_timeout: float) -> HandshakeResult:
        remote = self._remote
        return (self._local if remote is None else remote).dial(connect_timeout)


@final
class ClientRegistry:
    """Owns the lazy ``DisplayLink`` and per-process menu registrations.

    Thread-safe: ``_lock`` serializes connect/reconnect across the MCP
    lifespan task and tool threads. ``asks()`` is the public entry point: it connects
    when needed and hands out the ask port, never the link, so no caller of the
    registry can write to the display or retire a dial but through the registry's
    own verbs.
    """

    _client: DisplayLink | None
    _lock: threading.RLock
    _marker: DirtyMarker
    _reconnects: ReconnectSignal
    _route: _DisplayRoute

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._client = None
        self._lock = threading.RLock()
        self._marker = NullDirtyMarker()
        self._reconnects = ReconnectSignal()
        self._route = _DisplayRoute()
        return self

    def use_remote(self, dialer: DisplayDialer) -> None:
        """Set the Hub's remote scene dialer before starting its workers."""
        self._route.use_remote(dialer)

    @property
    def is_remote(self) -> bool:
        """Return whether the Display link bypasses local socket discovery."""
        return self._route.is_remote

    @property
    def is_connected(self) -> bool:
        """Report a live display connection — cheap, read-only, no I/O."""
        return self._client is not None and self._client.is_connected

    def attach_replicator(self, marker: DirtyMarker) -> None:
        """Wire the replicator marked dirty after a fresh connect (DES-068)."""
        self._marker = marker

    def announce_mesh(self, session: RosterSession) -> None:
        """Send the latest consent on the current link without starting a dial."""
        with self._lock:
            client = self._client
        if client is None:
            raise ConnectionError("Display not connected")
        client.announce_mesh(session, _DISPLAY_CLIENT_NAME)

    # PY-TS-14 OK: None is the dial's own default connect timeout, five seconds.
    def asks(self, connect_timeout: float | None = None) -> DisplayRequests:
        """Connect if needed, then return an ask port pinned to the dial in use.

        ``connect_timeout`` bounds a dial this call makes; ``None`` keeps the default.

        Connecting and pinning are one step under ``_lock``, so a drop cannot land
        between them. Raises what the dial or the pin raises when there is no display.
        """
        with self._lock:
            return self._connect_and_reconcile(connect_timeout).desk.asks()

    def _ensure_client(self) -> DisplayLink:
        """Create the lazy client on first use; its own service unit supervises.

        A dial the registry makes starts its reader in the same step
        (``open_as_hub``), so a connected link always has one. The D21 fallback
        dispatch is wired once, as the client is made.
        """
        if self._client is None:
            self._client = DisplayLink(
                self._route, connected=hub_display.rooms.connected
            )
            self._client.events.set_fallback_handler(HubInteractionDispatch.dispatch)
        return self._client

    @property
    def reconnects(self) -> ReconnectSignal:
        """The wait that paces a replicator while there is no display."""
        return self._reconnects

    def drop(self, dial: DialRef) -> None:
        """Retire the dial a caller saw fail, unless a redial already replaced it.

        The Hub ends it by its own policy: a sender that finds it gone blames
        nothing on what it was sending.
        """
        with self._lock:
            client = (
                self._client
            )  # ending a dial may read its socket: not under the lock
        if client is not None:
            client.drop_if_current(dial, cause="hub")

    def drop_unresponsive(self, dial: DialRef) -> None:
        """Retire a dial that is open but does not answer, unless a redial replaced it.

        An unanswering dial is evidence about the display that the display may outlive:
        its suspects are queued for charging as for a death, and carried to the next
        dial too. A sender pinned to it that finds it gone is charged to what it sent.
        """
        with self._lock:
            client = self._client
        if client is not None:
            client.drop_if_current(dial, cause="unresponsive")

    def forgive(self, dial: DialRef) -> None:
        """Withdraw the death an unresponsive ``dial`` left: its display was late."""
        with self._lock:
            client = self._client
        if client is not None:
            client.forgive(dial)

    def take_deaths(self) -> DeathQueue:
        """Hand over the display's death queue, once: its holder is the one charger."""
        with self._lock:
            return self._ensure_client().take_deaths()

    def take_writer(self) -> WriteSeat:
        """Hand over the display's write seat, once: its holder is the one writer."""
        with self._lock:
            return self._ensure_client().desk.take_seat()

    # PY-TS-14 OK: None is the dial's own default connect timeout, five seconds.
    def _connect_and_reconcile(
        self, connect_timeout: float | None = None
    ) -> DisplayLink:
        """Return the connected link, opening and reconciling a new dial if needed.

        The one choke point every fresh connect runs through (DES-068): the link
        declares the manifest inside its own connect step (a manifest that cannot be
        sent closes it), every manifested scene plus the menu is marked dirty, and
        the reconnect is noted for whoever waits on it.
        """
        client = self._ensure_client()
        if client.is_connected:
            return client
        scene_ids = client.open_as_hub(hub_display.live_scene_ids, connect_timeout)
        for scene_id in scene_ids:
            self._marker.mark_dirty(scene_id)
        self._marker.mark_menus()
        self._reconnects.reconnected()
        return client
