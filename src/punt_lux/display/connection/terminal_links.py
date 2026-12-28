"""TerminalLinks -- one terminal link per Hub, on the connection thread."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.connection.link_arrivals import (
    HubTerminalArrival,
    TerminalOffered,
)
from punt_lux.display.connection.terminal_link import TerminalLink

if TYPE_CHECKING:
    import selectors
    import socket

    from punt_lux.display.connection.inbox import Inbox
    from punt_lux.display.connection.link_arrivals import TerminalArrival
    from punt_lux.display.connection.link_requests import HubTerminalRequest
    from punt_lux.wire.model.hub_id import HubId

__all__ = ["TerminalLinks"]


@final
class TerminalLinks:
    """Route each terminal request to the owning Hub's link, and no other."""

    _inbox: Inbox
    _links: dict[HubId, TerminalLink]
    __slots__ = ("_inbox", "_links")

    def __new__(cls, inbox: Inbox) -> Self:
        self = super().__new__(cls)
        self._inbox = inbox
        self._links = {}
        return self

    def offer(self, hub: HubId, sock: socket.socket) -> None:
        """Give ``hub``'s link the connection it opened, and say it arrived."""
        self._link(hub).offer(sock)
        self._inbox.post(HubTerminalArrival(hub, TerminalOffered()))

    def apply(self, addressed: HubTerminalRequest) -> None:
        """Carry out a request on the link of the Hub it names."""
        self._link(addressed.hub).apply(addressed.request)

    def watch(self, sel: selectors.BaseSelector) -> None:
        """Register every open socket with ``sel``."""
        for link in self._links.values():
            link.watch(sel)

    def seconds_until_service(self) -> float:
        """Return the longest the loop may sleep before a link needs a pass."""
        return min(
            (link.seconds_until_service() for link in self._links.values()),
            default=float("inf"),
        )

    def serve(self) -> None:
        """Serve every link."""
        for link in self._links.values():
            link.serve()

    def close(self) -> None:
        """Close every link."""
        for terminal in self._links.values():
            terminal.close()

    def _link(self, hub: HubId) -> TerminalLink:
        if (link := self._links.get(hub)) is None:

            def post(arrival: TerminalArrival) -> None:
                self._inbox.post(HubTerminalArrival(hub, arrival))

            link = self._links[hub] = TerminalLink(hub.hostname, post)
        return link
