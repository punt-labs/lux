"""A frame's close button reaches the Hub as a frame-end event (DES-109)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.operations import OpError, RenderRequest, Scope

if TYPE_CHECKING:
    import pytest

    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.wire.operations.scene_results import SceneShown

_OWNER = ConnectionId("agent-1")


class _Recorder:
    def __init__(self) -> None:
        self.dirtied: list[SceneId] = []

    def mark_dirty(self, scene_id: SceneId) -> None:
        self.dirtied.append(scene_id)

    def mark_menus(self) -> None:
        """Unused: ending a frame never touches the menu bar."""


def _show(
    store: HubDisplay, scene: str, frame: dict[str, object]
) -> SceneShown | OpError:
    deps = SceneOperationsDeps(store, _Recorder(), hub_element_factory, Hub())
    request = RenderRequest.parse(
        {
            "scene_id": scene,
            "elements": [{"kind": "text", "id": "t", "content": "hi"}],
            "frame": frame,
        }
    )
    return SceneOperations(deps).render(request, scope=Scope.in_process(_OWNER))


def _isolate(monkeypatch: pytest.MonkeyPatch, store: HubDisplay) -> _Recorder:
    import punt_lux.hub as hub_module

    recorder = _Recorder()
    monkeypatch.setattr(hub_module, "hub_display", store)
    monkeypatch.setattr("punt_lux.hub.replicator_instance.hub_replicator", recorder)
    return recorder


def _end(frame_id: str, scene_id: SceneId) -> None:
    HubInteractionDispatch.dispatch(
        RemoteEventHandlerInvocation(
            element_id=frame_id,
            action="frame_end",
            event_kind="frame_end",
            scene_id=str(scene_id),
        )
    )


def _scoped(local: str) -> str:
    return ConnectionScopedId.compose(_OWNER, local)


def test_frame_end_removes_a_default_frame(monkeypatch: pytest.MonkeyPatch) -> None:
    store = HubStoreFactory().display
    _show(store, "s1", {"frame_id": "board"})
    recorder = _isolate(monkeypatch, store)
    scene = SceneId(_scoped("s1"))

    _end(_scoped("board"), scene)

    assert store.scene_roots(scene) == []
    assert recorder.dirtied == [scene]


def test_frame_end_on_a_none_frame_is_dropped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = HubStoreFactory().display
    _show(store, "s1", {"frame_id": "board", "end_action": "none"})
    recorder = _isolate(monkeypatch, store)
    scene = SceneId(_scoped("s1"))

    _end(_scoped("board"), scene)

    assert store.scene_roots(scene) != []
    assert recorder.dirtied == []


def test_frame_end_for_an_unknown_frame_changes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = HubStoreFactory().display
    recorder = _isolate(monkeypatch, store)

    _end(_scoped("ghost"), SceneId(_scoped("s1")))

    assert recorder.dirtied == []


def test_a_conflicting_declaration_into_one_frame_is_rejected() -> None:
    store = HubStoreFactory().display
    _show(store, "s1", {"frame_id": "board"})

    result = _show(store, "s2", {"frame_id": "board", "end_action": "none"})

    assert isinstance(result, OpError)
    assert result.code == "rejected"
    assert store.frames.scenes_in_frame(_scoped("board")) == [SceneId(_scoped("s1"))]


def test_a_matching_declaration_joins_the_frame() -> None:
    store = HubStoreFactory().display
    _show(store, "s1", {"frame_id": "board", "end_action": "none"})

    result = _show(store, "s2", {"frame_id": "board", "end_action": "none"})

    assert not isinstance(result, OpError)
    assert len(store.frames.scenes_in_frame(_scoped("board"))) == 2


def test_a_lone_scene_may_redeclare_its_own_frame() -> None:
    store = HubStoreFactory().display
    _show(store, "s1", {"frame_id": "board"})

    result = _show(store, "s1", {"frame_id": "board", "end_action": "none"})

    assert not isinstance(result, OpError)
