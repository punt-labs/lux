"""Route committed scene changes to the owning connection under the store lock."""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Protocol, Self, final, runtime_checkable

from punt_lux.hub.callback_ports import CallbackListener
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.messages.scene_notice import SceneNotice, SceneRemoved

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.hub.scene_contents import SceneContents
    from punt_lux.hub.scene_eviction import SceneEviction
    from punt_lux.wire.model.ids import SceneId

__all__ = ["SceneUpdates"]


@runtime_checkable
class _SceneListener(CallbackListener, Protocol):
    """Optional scene delivery on a connection's existing listen leg."""

    def scene_changed(self, notice: SceneNotice | SceneRemoved) -> None:
        """Queue the notice without blocking the store."""
        ...


@final
class SceneUpdates:
    """A replacement removes old roots first. Publish only the final membership."""

    __slots__ = ("_clients", "_contents", "_empty", "_eviction", "_replacing")
    _empty: Callable[[SceneId], None]
    _contents: SceneContents
    _eviction: SceneEviction
    _clients: HubClientRegistry
    _replacing: set[SceneId]

    def __new__(
        cls,
        clients: HubClientRegistry,
        eviction: SceneEviction,
        contents: SceneContents,
    ) -> Self:
        self = super().__new__(cls)
        self._clients = clients
        self._contents = contents
        self._eviction = eviction
        self._replacing = set()
        self._empty = lambda _scene: None
        return self

    def when_empty(self, notify: Callable[[SceneId], None]) -> None:
        """Run a store callback on final removal, independent of any listener."""
        self._empty = notify

    @contextmanager
    def replacing(self, scene_id: SceneId, title: str) -> Generator[None]:
        """Report a completed show or an eviction that survived a failed show."""
        occupied = self._contents.holds_roots(scene_id)
        completed = False
        self._replacing.add(scene_id)
        try:
            yield
            completed = True
        finally:
            self._replacing.discard(scene_id)
            if completed or (occupied and not self._contents.holds_roots(scene_id)):
                self._send(scene_id, title)

    def removed(self, scene_id: SceneId) -> None:
        """Report the last root leaving through an explicit clear, close or expiry."""
        if scene_id not in self._replacing:
            self._send(scene_id, "")

    def drop_scene_roots(self, scene_id: SceneId) -> None:
        """Report one frame eviction even when detached roots have no observers."""
        if not self._contents.holds_roots(scene_id):
            return
        with self.replacing(scene_id, ""):
            self._eviction.drop_scene_roots(scene_id)

    def _send(self, scene_id: SceneId, title: str) -> None:
        """Only connection-scoped scene IDs have a remote recipient."""
        if not self._contents.holds_roots(scene_id):
            self._empty(scene_id)
        try:
            owner = ConnectionScopedId.from_composed(scene_id)
        except ValueError:
            return
        session = self._clients.session_of(owner.connection_id)
        if session is None:
            return
        listener = session.listener
        if isinstance(listener, _SceneListener):
            listener.scene_changed(
                SceneNotice(scene_id=owner.local_id, title=title)
                if self._contents.holds_roots(scene_id)
                else SceneRemoved(scene_id=owner.local_id)
            )
