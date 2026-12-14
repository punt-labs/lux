"""A scene resend carries the generation the Hub's frame is showing (DES-109)."""

from __future__ import annotations

from typing import Self

from punt_lux.hub.frame_owner_facts import NoFrameOwnerFacts
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations import OpError, RenderRequest, Scope

_OWNER = ConnectionId("agent-1")


class _Marks:
    def mark_dirty(self, scene_id: SceneId) -> None:
        """Ignore scene marks."""

    def mark_menus(self) -> None:
        """Ignore menu marks."""


class _Pusher:
    _sent: list[SceneMessage]
    __slots__ = ("_sent",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._sent = []
        return self

    @property
    def sent(self) -> list[SceneMessage]:
        return self._sent

    def send_scene(self, message: SceneMessage) -> None:
        self._sent.append(message)


def test_the_snapshot_resend_carries_the_generation_the_show_reported() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    deps = SceneOperationsDeps(store, _Marks(), hub_element_factory, Hub())
    shown = SceneOperations(deps).render(
        RenderRequest.parse(
            {
                "scene_id": "s1",
                "elements": [{"kind": "text", "id": "t", "content": "hi"}],
                "frame": {"frame_id": "board"},
            }
        ),
        scope=Scope.in_process(_OWNER),
    )
    assert not isinstance(shown, OpError)
    assert shown.frame_generation is not None
    pusher = _Pusher()

    store.reader.snapshot(SceneId(ConnectionScopedId.compose(_OWNER, "s1"))).push(
        pusher, NoFrameOwnerFacts()
    )

    (message,) = pusher.sent
    assert message.frame_generation == shown.frame_generation
    assert message.frame_generation != FrameGeneration.never_shown()
