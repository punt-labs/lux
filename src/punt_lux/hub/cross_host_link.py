"""CrossHostEndpoint -- a remote Display's dialable address (DES-090 W10).

Kept out of :mod:`display_link` so that module need not import
:class:`CrossHostConnector` (the ``AF_UNIX`` client stays free of the TLS
transport it does not use), and out of :mod:`cross_host_connector` so that
module need not import :class:`DisplayLink` (no import cycle). This one small
value class is the seam that wires the two together: it holds where and how to
reach a remote Display, and :meth:`dial` builds the :class:`DisplayLink` that
speaks to it over the cross-host mTLS leg.
"""

from __future__ import annotations

import ssl
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.cross_host_connector import CrossHostConnector
from punt_lux.hub.display_link import DisplayLink
from punt_lux.hub.mesh.dispatch import MeshDispatch
from punt_lux.hub.mesh.introduction_feedback import IntroductionFeedback
from punt_lux.hub.mesh.link import MeshCredentials
from punt_lux.hub.mesh.mesh_admin import MeshAdmin
from punt_lux.hub.mesh.roster_handoff import RosterHandoff
from punt_lux.kernel.display_defaults import DEFAULT_RECV_TIMEOUT

__all__ = ["CrossHostEndpoint"]

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.hub.mesh.roster_handoff import RosterSession
    from punt_lux.trust.display_tls_settings import DisplayTlsSettings


@final
class CrossHostEndpoint:
    """A remote Display's ``host:port`` plus the Hub's own mTLS context."""

    _host: str
    _port: int
    _ssl_context: ssl.SSLContext
    _material: MeshCredentials | None
    _feedback: IntroductionFeedback
    __slots__ = ("_feedback", "_host", "_material", "_port", "_ssl_context")

    def __new__(cls, host: str, port: int, ssl_context: ssl.SSLContext) -> Self:
        self = super().__new__(cls)
        self._host = host
        self._port = port
        self._ssl_context = ssl_context
        self._material = None
        self._feedback = IntroductionFeedback()
        return self

    @classmethod
    def from_settings(cls, tls: DisplayTlsSettings) -> Self:
        """Bind Display discovery and fresh Room handshakes to the same CA."""
        context = tls.context(ssl.Purpose.SERVER_AUTH)
        endpoint = cls(tls.host, tls.port, context)
        endpoint._material = MeshCredentials.from_display(tls.credential_paths, context)
        return endpoint

    def dial(
        self,
        *,
        name: str,
        connect_timeout: float = 5.0,
        recv_timeout: float = DEFAULT_RECV_TIMEOUT,
    ) -> DisplayLink:
        """Return a :class:`DisplayLink` that dials this Display over TCP+mTLS.

        The cross-host leg is always ``kind="hub"`` -- the cross-host listener
        refuses ``kind="test"`` outright (T6) -- and never auto-spawns: a
        remote Display is the user's own process, never one a Hub starts. Once
        connected, every ``DisplayLink`` method behaves exactly as on the
        ``AF_UNIX`` leg; only the injected dialer differs (``system.tex``
        §"Connect, cross-host").
        """
        return DisplayLink(
            self.scene_dialer(name),
            connect_timeout=connect_timeout,
            recv_timeout=recv_timeout,
        )

    def scene_dialer(self, name: str) -> CrossHostConnector:
        """Build the authenticated dialer for the Hub's scene connection."""
        dialer = CrossHostConnector(
            host=self._host, port=self._port, ssl_context=self._ssl_context, name=name
        )
        dialer.report_introductions_to(self._feedback)
        return dialer

    def mesh_controls(
        self,
        announce: Callable[[RosterSession], None],
        *,
        dispatch: MeshDispatch | None = None,
    ) -> MeshAdmin:
        """Scope the local controls to this Display's verified name and trust set."""
        return MeshAdmin(
            RosterHandoff.authority(self._ssl_context, self._host),
            announce,
            self._material,
            dispatch if dispatch is not None else MeshDispatch(),
            feedback=self._feedback,
        )

    def terminal_dialer(self) -> CrossHostConnector:
        """Build the authenticated dialer for the Hub's terminal connection."""
        return CrossHostConnector(
            host=self._host,
            port=self._port,
            ssl_context=self._ssl_context,
            name="lux-hub-terminal",
            kind="terminal",
        )
