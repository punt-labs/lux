"""Bind the dispatcher's dedicated frame handler to the trusted roster."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, final

from punt_lux.operations.peer_reads.rpc import FrameRPC

if TYPE_CHECKING:
    from collections.abc import Callable, Collection

    from punt_lux.operations.peer_reads.owner import FrameOwner
    from punt_lux.operations.peer_reads.rpc import FrameLink


@final
@dataclass(slots=True)
class FrameRoster:
    """Publish one immutable view of the consenting layout to reader threads."""

    _current: tuple[str, tuple[str, ...]] = ("", ())

    def __call__(self, layout: str) -> tuple[str, ...]:
        current, peers = self._current
        return peers if layout == current else ()

    def expect(self, layout: str, peers: tuple[str, ...]) -> None:
        """Replace the roster or clear only the layout being withdrawn."""
        # Cleanup of a previous board can follow the new layout's introduction.
        if peers or self._current[0] == layout:
            self._current = layout, peers


@final
@dataclass(frozen=True, slots=True, eq=False)
class FramePeers:
    """One dispatcher callback per Hub. Only its event loop writes the links."""

    owner: FrameOwner
    expected: Callable[[str], Collection[str]]
    _links: dict[tuple[str, str], FrameRPC] = field(
        default_factory=dict[tuple[str, str], FrameRPC], init=False
    )

    def expect(self, layout: str, peers: tuple[str, ...]) -> None:
        """Update the live roster when this reader owns its expected set."""
        if isinstance(self.expected, FrameRoster):
            self.expected.expect(layout, peers)

    async def __call__(self, link: FrameLink) -> None:
        hello = link.session.hello
        key = hello.layout_id, hello.instance_id
        if not link.session.current() or hello.instance_id not in self.expected(key[0]):
            raise ConnectionError("unexpected frame peer")
        rpc = FrameRPC(link, self.owner)
        self._links[key] = rpc
        try:
            await rpc.run()
        finally:
            if self._links.get(key) is rpc:
                del self._links[key]

    def roster(self, layout: str) -> dict[str, FrameRPC | None]:
        """Resolve only trusted remote store IDs, preserving offline entries."""
        return {peer: self._links.get((layout, peer)) for peer in self.expected(layout)}
