"""A store with a fake clock and the shows an owner makes into it (DES-109 tests)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.client_calls import ClientCalls
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.menu_presence import MarkMenusSink
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations import RenderRequest, Scope
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.scene_results import SceneShown

if TYPE_CHECKING:
    from punt_lux.hub.call_entry import SessionTicket
    from punt_lux.hub.client_calls import PendingCall
    from punt_lux.wire.model.owner_counts import PushNumber, ShowRequestId
    from punt_lux.wire.operations.show_outcome import ShowOutcome

__all__ = ["Leg", "Rig"]


@final
class _Marker:
    def mark_dirty(self, scene_id: SceneId) -> None:
        """Ignore scene marks."""

    def mark_menus(self) -> None:
        """Ignore menu marks."""


@final
class _Clock:
    now: float
    __slots__ = ("now",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.now = 0.0
        return self

    def __call__(self) -> float:
        return self.now


class Leg:
    """A leg that holds the slot and carries typed requests, like a real listen leg."""

    _calls: ClientCalls
    _ticket: SessionTicket
    _sent: list[PendingCall]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._calls = ClientCalls(boot="rig")
        self._ticket = self._calls.open_session()
        self._sent = []
        return self

    def wake(self) -> None:
        """Occupies the slot only."""

    def relay(
        self, service: str, operation: str, payload: dict[str, object]
    ) -> PendingCall:
        """Enter the request in this leg's own call table."""
        call = self._calls.enter(self._ticket, service, operation, payload)
        self._sent.append(call)
        return call

    def holds_pending_calls(self) -> bool:
        """Return whether any request entered on this leg still awaits an outcome."""
        return any(self._calls.is_pending(call.frame.request_id) for call in self._sent)

    def end_calls(self) -> None:
        """Resolve every call pending on this leg as lost."""
        self._calls.end_session(self._ticket)


def identity(program: str) -> ClientIdentity:
    return ClientIdentity(
        kind="applet",
        name=f"lux · lux · #1 · {program}",
        repo="/w/lux",
        host="okinos",
    )


class Rig:
    """One store with its clock, and the shows an owner makes into it."""

    clock: _Clock
    factory: HubStoreFactory
    grace: GraceSetting
    legs: dict[ConnectionId, Leg]

    def __init__(self, period: GracePeriod) -> None:
        self.clock = _Clock()
        self.grace = GraceSetting(period)
        self.factory = HubStoreFactory(self.grace, self.clock, Hub())
        marker = _Marker()
        self.factory.lifecycle.present_as(marker, MarkMenusSink(marker))
        self.legs = {}

    @staticmethod
    def identity(program: str) -> ClientIdentity:
        return identity(program)

    def connect(self, owner: ConnectionId) -> Leg:
        leg = Leg()
        self.legs[owner] = leg
        self.factory.lifecycle.attach(owner, identity(str(owner)), leg, UNOBSERVED)
        return leg

    def disconnect(self, owner: ConnectionId, leg: Leg) -> None:
        self.factory.lifecycle.detach(owner, leg)

    def show(
        self,
        owner: ConnectionId,
        scene: str,
        *,
        frame: str = "board",
        lifetime: str = "owned",
        end_action: str = "hub_remove",
        request_id: ShowRequestId | None = None,
        elements: list[dict[str, object]] | None = None,
        push: PushNumber | None = None,
    ) -> SceneShown | OpError:
        deps = SceneOperationsDeps(
            self.factory.display, _Marker(), hub_element_factory, Hub()
        )
        request = RenderRequest.parse(
            {
                "scene_id": scene,
                "elements": elements or [{"kind": "text", "id": "t", "content": "hi"}],
                "frame": {
                    "frame_id": frame,
                    "lifetime": lifetime,
                    "end_action": end_action,
                    **(
                        {"request_id": request_id.model_dump()}
                        if request_id is not None
                        else {}
                    ),
                    **({"push": push.model_dump()} if push is not None else {}),
                },
            }
        )
        return SceneOperations(deps).render(request, scope=Scope.in_process(owner))

    def show_outcome(self, owner: ConnectionId, request: ShowRequestId) -> ShowOutcome:
        return self.factory.display.frames.show_outcome(owner, request)

    def scenes(self, owner: ConnectionId, frame: str = "board") -> list[SceneId]:
        scoped = ConnectionScopedId.compose(owner, frame)
        return self.factory.display.frames.scenes_in_frame(scoped)

    def holds_content(self, owner: ConnectionId, scene: str) -> bool:
        scoped = SceneId(ConnectionScopedId.compose(owner, scene))
        return bool(self.factory.display.scene_roots(scoped))

    def sweep(self) -> frozenset[SceneId]:
        return self.factory.display.frames.expire_due()
