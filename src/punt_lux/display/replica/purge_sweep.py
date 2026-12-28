"""PurgeSweep — drops every scene a Hub's manifest or death orphans.

The policy for which scenes are orphans is :class:`ManifestPurge`'s; the sweep
hands each one to the departure, so a purged scene leaves its frame the way every
other departing scene does. The exception is a terminal whose Hub is gone: its
shell may still be running, so its frame stays, unavailable, until that Hub,
restarted, shows it again or the user closes it (DES-165).
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.replica.element_walk import SceneTreeWalk
from punt_lux.display.replica.hub_instances import HubInstances
from punt_lux.display.replica.manifest_purge import ManifestPurge
from punt_lux.wire.model.identity import HubScopedKey

if TYPE_CHECKING:
    from punt_lux.display.replica.frame import Frame
    from punt_lux.display.replica.frame_book import FrameBook
    from punt_lux.display.replica.scene_departure import SceneDeparture
    from punt_lux.wire.model.identity import HubId

__all__ = ["PurgeSweep"]


@final
class PurgeSweep:
    """Sweeps a manifest's orphans out of the frames that still hold them."""

    _book: FrameBook
    _purge: ManifestPurge
    _departure: SceneDeparture
    _instances: HubInstances
    _successions: list[tuple[HubScopedKey, HubScopedKey]]
    __slots__ = ("_book", "_departure", "_instances", "_purge", "_successions")

    def __new__(cls, book: FrameBook, departure: SceneDeparture) -> Self:
        self = super().__new__(cls)
        self._book = book
        self._purge = ManifestPurge(book)
        self._departure = departure
        self._instances = HubInstances()
        self._successions = []
        return self

    def run(
        self, hub: HubId, manifest: frozenset[str], live_hubs: frozenset[HubId]
    ) -> None:
        """Drop each orphan scene whose frame is still held; keep lost terminals."""
        for frame_key, scene_id in self._purge.candidates(hub, manifest, live_hubs):
            frame = self._book.frame(frame_key.local, frame_key.hub)
            if frame is None:
                continue
            if frame.hub not in live_hubs and self._is_terminal(frame, scene_id):
                self._departure.lost.lose(frame.hub, scene_id)
            else:
                self._departure.of_purge(frame, scene_id)

    @property
    def instances(self) -> HubInstances:
        """Return the record of which Hub restarts which."""
        return self._instances

    def depart(self, hub: HubId) -> None:
        """Lose ``hub``'s terminals: its connection ended."""
        for frame in self._book.all():
            if frame.hub == hub:
                for scene_id in filter(partial(self._is_terminal, frame), frame.scenes):
                    self._departure.lost.lose(hub, scene_id)

    def supersede(self, frame_id: str, hub: HubId) -> None:
        """Drop the terminal that its own Hub, restarted, now shows.

        The layout keeps its place by host and frame id, so the new frame takes
        it, and its turn for the keys. A terminal's frame id names its session,
        which no other shell has.
        """
        for frame in self._book.all():
            if frame.frame_id == frame_id and self._instances.is_restart(
                frame.hub, hub
            ):
                self._drop_terminals(frame)
                if self._book.frame(frame_id, frame.hub) is None:
                    old = HubScopedKey(frame.hub, frame_id)
                    self._successions.append((old, HubScopedKey(hub, frame_id)))

    def take_successions(self) -> tuple[tuple[HubScopedKey, HubScopedKey], ...]:
        """Return, once, each frame superseded and the one that succeeds it."""
        taken = tuple(self._successions)
        self._successions.clear()
        return taken

    def _drop_terminals(self, frame: Frame) -> None:
        for scene_id in list(filter(partial(self._is_terminal, frame), frame.scenes)):
            self._departure.of_purge(frame, scene_id)

    @staticmethod
    def _is_terminal(frame: Frame, scene_id: str) -> bool:
        """Return whether the frame's scene ``scene_id`` holds a terminal."""
        scene = frame.scenes.get(scene_id)
        if scene is None:
            return False
        return bool(SceneTreeWalk().terminal_sessions(scene.elements))
