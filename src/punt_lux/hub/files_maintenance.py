"""Authority of the local Files listener over its own existing windows."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, final, runtime_checkable

from punt_lux.hub.callback_ports import CallbackListener
from punt_lux.hub.service_registry import ServiceKey
from punt_lux.kernel.checkout import Checkout
from punt_lux.kernel.local_host import LocalHost
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId

if TYPE_CHECKING:
    from punt_lux.hub.client_lifecycle import ClientLifecycle
    from punt_lux.hub.client_session import ClientSession
    from punt_lux.hub.frame_lifecycle import FrameLifecycle
    from punt_lux.hub.hub_clients import HubClientRegistry
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.ids import SceneId
    from punt_lux.wire.model.scope import Scope


@runtime_checkable
class FilesListener(CallbackListener, Protocol):
    """Verify the credential issued privately to one WebSocket."""

    def authenticates_files(self, owner: ConnectionId, token: str) -> bool: ...


@final
@dataclass(frozen=True, slots=True)
class FilesMaintenance:
    """The store lock serializes listener changes, generation checks and effects."""

    _lifecycle: ClientLifecycle
    _clients: HubClientRegistry
    _frames: FrameLifecycle
    _bound: dict[SceneId, FrameGeneration] = field(
        default_factory=dict["SceneId", "FrameGeneration"], init=False
    )

    def serves(self, owner: ConnectionId) -> bool:
        """Recognize a service connection without granting it any privileges."""
        key = ServiceKey("files.maintenance", LocalHost.name())
        return (key, owner) in self._lifecycle.services()

    def provider(self) -> CallbackListener | None:
        """Resolve the exact listener that accepts a local open request."""
        return self._lifecycle.service_leg(ServiceKey("files", LocalHost.name()))

    def _listener(self, owner: ConnectionId) -> CallbackListener | None:
        """Require the same leg for maintenance, the live owner and any public open."""
        host = LocalHost.name()
        leg = self._lifecycle.service_leg(ServiceKey("files.maintenance", host))
        public = self.provider()
        session = self._clients.live_sessions().get(owner)
        if session is None or session.listener is not leg:
            return None
        if public is not None and public is not leg:
            return None
        return leg

    def authentic(self, scope: Scope) -> bool:
        """Require proof from the active local Files listener."""
        local = scope.client_host.address in ("127.0.0.1", "::1")
        if not scope.files_session or not local:
            return False
        leg = self._listener(scope.connection_id)
        return isinstance(leg, FilesListener) and leg.authenticates_files(
            scope.connection_id, scope.files_session
        )

    @staticmethod
    def valid(local: str) -> bool:
        """Files uses one path digest for both the scene and the frame."""
        return re.fullmatch(r"files-[0-9a-f]{12}", local) is not None

    def bind(self, scene: SceneId) -> None:
        """Remember a showing created by a user launch or a Files permit."""
        self._bound[scene] = self._frames.generation_of(scene)

    def removed(self, scene: SceneId) -> None:
        """Forget the binding when the showing ends."""
        self._bound.pop(scene, None)

    def bound(self, scene: SceneId) -> bool:
        """Maintenance cannot change a different showing or a multi-scene frame."""
        return (
            scene in self._bound
            and self._frames.generation_of(scene) == self._bound[scene]
            and self._frames.scenes_in_frame(scene) == [scene]
            and self._frames.has_content(scene)
        )

    def scenes(self, owner: ConnectionId) -> tuple[str, ...]:
        """Return no titles, contents, Room data or other owners' identifiers."""
        owned: list[str] = []
        for scene in self._bound:
            key = ConnectionScopedId.from_composed(scene)
            if key.connection_id == owner and self.bound(scene):
                owned.append(key.local_id)
        return tuple(sorted(owned))

    def checkouts(self) -> tuple[str, ...]:
        """Project the local clients down to canonical, enabled checkout roots."""
        roots: set[str] = set()
        for client in self._clients.live_sessions().values():
            if (repo := self._local_repo(client)) and (
                root := self._enabled_root(repo)
            ):
                roots.add(root)
        return tuple(sorted(roots))

    @staticmethod
    def _local_repo(client: ClientSession) -> str | None:
        """Require both a local declaration and an observed loopback contact."""
        who = client.identity
        if not who or not who.repo or who.host != LocalHost.name():
            return None
        if not set(client.client_hosts.names).intersection({"127.0.0.1", "::1"}):
            return None
        return who.repo

    @staticmethod
    def _enabled_root(repo: str) -> str | None:
        """Ignore an unavailable checkout without losing the other clients' roots."""
        try:
            folder = Path(repo)
            if not folder.is_absolute() or not folder.is_dir():
                return None
            checkout = Checkout.find(folder.resolve())
            if checkout and checkout.belongs_on_list:
                return str(checkout.root)
        except (OSError, ValueError, RuntimeError):
            return None
        return None
