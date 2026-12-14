"""A frame's close button reaches the Hub as a frame-end event (DES-109)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.operations import OpError, RenderRequest, Scope

if TYPE_CHECKING:
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.wire.operations.scene_results import SceneShown

_OWNER = ConnectionId("agent-1")


class _Recorder:
    _dirtied: list[SceneId]
    __slots__ = ("_dirtied",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._dirtied = []
        return self

    @property
    def dirtied(self) -> list[SceneId]:
        return self._dirtied

    def mark_dirty(self, scene_id: SceneId) -> None:
        self._dirtied.append(scene_id)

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


def _end(store: HubDisplay, frame_id: str, scene_id: SceneId) -> None:
    """Press the close button of the showing the Hub holds now."""
    _end_at_generation(frame_id, scene_id, store.frames.generation_of(frame_id))


def _scoped(local: str) -> str:
    return ConnectionScopedId.compose(_OWNER, local)


def test_frame_end_removes_a_default_frame(monkeypatch: pytest.MonkeyPatch) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    _show(store, "s1", {"frame_id": "board"})
    recorder = _isolate(monkeypatch, store)
    scene = SceneId(_scoped("s1"))

    _end(store, _scoped("board"), scene)

    assert store.scene_roots(scene) == []
    assert recorder.dirtied == [scene]


def test_frame_end_on_a_none_frame_is_dropped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    _show(store, "s1", {"frame_id": "board", "end_action": "none"})
    recorder = _isolate(monkeypatch, store)
    scene = SceneId(_scoped("s1"))

    _end(store, _scoped("board"), scene)

    assert store.scene_roots(scene) != []
    assert recorder.dirtied == [scene]


def test_frame_end_for_an_unknown_frame_changes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    recorder = _isolate(monkeypatch, store)

    scene = SceneId(_scoped("s1"))

    _end(store, _scoped("ghost"), scene)

    assert recorder.dirtied == [scene]


def test_a_conflicting_declaration_into_one_frame_is_rejected() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    _show(store, "s1", {"frame_id": "board"})

    result = _show(store, "s2", {"frame_id": "board", "end_action": "none"})

    assert isinstance(result, OpError)
    assert result.code == "rejected"
    assert store.frames.scenes_in_frame(_scoped("board")) == [SceneId(_scoped("s1"))]


def test_a_matching_declaration_joins_the_frame() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    _show(store, "s1", {"frame_id": "board", "end_action": "none"})

    result = _show(store, "s2", {"frame_id": "board", "end_action": "none"})

    assert not isinstance(result, OpError)
    assert len(store.frames.scenes_in_frame(_scoped("board"))) == 2


_BOARD_CONFLICT = (
    "frame 'board' declares frame_lifetime='detached', "
    "frame_end_action='hub_remove'; this show declares frame_end_action='none'"
)


def test_a_lone_scene_may_not_redeclare_its_own_frame() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    _show(store, "s1", {"frame_id": "board"})

    result = _show(store, "s1", {"frame_id": "board", "end_action": "none"})

    assert isinstance(result, OpError)
    assert result.code == "rejected"
    assert store.frames.presentation_for(SceneId(_scoped("s1"))).ending.endable


def test_the_refusal_names_the_frame_and_both_declarations() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    _show(store, "s1", {"frame_id": "board"})

    result = _show(store, "s2", {"frame_id": "board", "end_action": "none"})

    assert isinstance(result, OpError)
    assert result.reason == _BOARD_CONFLICT


def test_a_scene_moving_into_a_differently_declared_frame_is_refused() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    _show(store, "s1", {"frame_id": "board"})
    _show(store, "s2", {"frame_id": "other", "end_action": "none"})

    result = _show(store, "s2", {"frame_id": "board", "end_action": "none"})

    assert isinstance(result, OpError)
    assert result.reason == _BOARD_CONFLICT
    assert store.frames.scenes_in_frame(_scoped("board")) == [SceneId(_scoped("s1"))]


def test_a_scene_moving_into_a_matching_frame_is_accepted() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    _show(store, "s1", {"frame_id": "board", "end_action": "none"})
    _show(store, "s2", {"frame_id": "other"})

    result = _show(store, "s2", {"frame_id": "board", "end_action": "none"})

    assert not isinstance(result, OpError)


def test_frame_end_naming_another_frames_scene_removes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    _show(store, "s1", {"frame_id": "board"})
    _show(store, "s2", {"frame_id": "other"})
    recorder = _isolate(monkeypatch, store)
    board_scene = SceneId(_scoped("s1"))
    other_scene = SceneId(_scoped("s2"))

    _end(store, _scoped("board"), other_scene)

    assert store.scene_roots(board_scene) != []
    assert recorder.dirtied == [board_scene]


def test_a_dropped_frame_end_warns_with_frame_and_reason(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    _show(store, "s1", {"frame_id": "board", "end_action": "none"})
    _isolate(monkeypatch, store)

    with caplog.at_level(logging.WARNING):
        _end(store, _scoped("board"), SceneId(_scoped("s1")))

    warning = next(r for r in caplog.records if r.levelno == logging.WARNING)
    assert _scoped("board") in warning.getMessage()
    assert "not endable" in warning.getMessage()


class _Leg:
    def wake(self) -> None:
        """Occupies the listener slot only."""


def test_owned_without_a_listen_leg_is_refused_as_push_required() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display

    result = _show(store, "s1", {"frame_id": "board", "lifetime": "owned"})

    assert isinstance(result, OpError)
    assert result.code == "push_required"
    assert store.frames.scenes_in_frame(_scoped("board")) == []


def test_owned_with_a_listen_leg_is_accepted() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    factory.lifecycle.attach(
        _OWNER, ClientIdentity(kind="app", name="owner"), _Leg(), UNOBSERVED
    )

    result = _show(factory.display, "s1", {"frame_id": "board", "lifetime": "owned"})

    assert not isinstance(result, OpError)


def test_detached_needs_no_listen_leg() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display

    result = _show(store, "s1", {"frame_id": "board"})

    assert not isinstance(result, OpError)


def test_a_cleared_frame_may_be_declared_afresh_before_the_display_reclaims_it() -> (
    None
):
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    deps = SceneOperationsDeps(store, _Recorder(), hub_element_factory, Hub())
    operations = SceneOperations(deps)
    _show(store, "s1", {"frame_id": "board"})
    operations.clear(scope=Scope.in_process(_OWNER))
    assert store.scene_roots(SceneId(_scoped("s1"))) == []

    result = _show(store, "s2", {"frame_id": "board", "end_action": "none"})

    assert not isinstance(result, OpError)


def test_a_cleared_scene_does_not_make_a_none_frame_endable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    deps = SceneOperationsDeps(store, _Recorder(), hub_element_factory, Hub())
    _show(store, "s1", {"frame_id": "board"})
    SceneOperations(deps).clear(scope=Scope.in_process(_OWNER))
    _show(store, "s2", {"frame_id": "board", "end_action": "none"})
    _isolate(monkeypatch, store)
    kept = SceneId(_scoped("s2"))

    _end(store, _scoped("board"), kept)

    assert store.scene_roots(kept) != []


def test_a_close_naming_a_cleared_scene_does_not_end_its_replacement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    deps = SceneOperationsDeps(store, _Recorder(), hub_element_factory, Hub())
    _show(store, "a", {"frame_id": "board"})
    SceneOperations(deps).clear(scope=Scope.in_process(_OWNER))
    _show(store, "b", {"frame_id": "board"})
    recorder = _isolate(monkeypatch, store)
    stale, kept = SceneId(_scoped("a")), SceneId(_scoped("b"))

    _end(store, _scoped("board"), stale)

    assert store.scene_roots(kept) != []
    assert set(recorder.dirtied) == {stale, kept}


def _end_at_generation(
    frame_id: str, scene_id: SceneId, generation: FrameGeneration
) -> None:
    HubInteractionDispatch.dispatch(
        RemoteEventHandlerInvocation(
            element_id=frame_id,
            action="frame_end",
            event_kind="frame_end",
            scene_id=str(scene_id),
            value=generation.model_dump(),
        )
    )


def test_a_delayed_close_of_an_older_generation_leaves_the_replacement_frame(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    first = _show(store, "s1", {"frame_id": "board"})
    assert not isinstance(first, OpError)
    assert first.frame_generation is not None
    recorder = _isolate(monkeypatch, store)
    scene = SceneId(_scoped("s1"))
    store.frames.remove_frame(_scoped("board"))
    replacement = _show(store, "s1", {"frame_id": "board"})
    assert not isinstance(replacement, OpError)
    assert replacement.frame_generation != first.frame_generation

    with caplog.at_level(logging.WARNING):
        _end_at_generation(_scoped("board"), scene, first.frame_generation)

    assert store.scene_roots(scene) != []
    assert recorder.dirtied == [scene]
    assert "stale" in caplog.text


def test_a_close_of_the_live_generation_ends_the_frame(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    shown = _show(store, "s1", {"frame_id": "board"})
    assert not isinstance(shown, OpError)
    assert shown.frame_generation is not None
    _isolate(monkeypatch, store)
    scene = SceneId(_scoped("s1"))

    _end_at_generation(_scoped("board"), scene, shown.frame_generation)

    assert store.scene_roots(scene) == []


def test_a_close_without_a_generation_is_dropped_and_the_display_resynced(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    _show(store, "s1", {"frame_id": "board"})
    recorder = _isolate(monkeypatch, store)
    scene = SceneId(_scoped("s1"))

    with caplog.at_level(logging.WARNING):
        HubInteractionDispatch.dispatch(
            RemoteEventHandlerInvocation(
                element_id=_scoped("board"),
                action="frame_end",
                event_kind="frame_end",
                scene_id=str(scene),
            )
        )

    assert store.scene_roots(scene) != []
    assert "carries no generation" in caplog.text
    assert recorder.dirtied == [scene]


def test_a_close_carrying_never_shown_is_refused(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    _show(store, "s1", {"frame_id": "board"})
    recorder = _isolate(monkeypatch, store)
    scene = SceneId(_scoped("s1"))

    with caplog.at_level(logging.WARNING):
        _end_at_generation(_scoped("board"), scene, FrameGeneration.never_shown())

    assert store.scene_roots(scene) != []
    assert recorder.dirtied == [scene]
    assert "close from a frame never drawn" in caplog.text
    assert "stale close" not in caplog.text


@pytest.mark.parametrize("serial", [True, "1", 1.0])
def test_a_close_whose_serial_is_wrongly_typed_never_matches_the_live_generation(
    monkeypatch: pytest.MonkeyPatch, serial: object
) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    shown = _show(store, "s1", {"frame_id": "board"})
    assert not isinstance(shown, OpError)
    assert shown.frame_generation is not None
    assert shown.frame_generation.serial == 1
    recorder = _isolate(monkeypatch, store)
    scene = SceneId(_scoped("s1"))

    HubInteractionDispatch.dispatch(
        RemoteEventHandlerInvocation(
            element_id=_scoped("board"),
            action="frame_end",
            event_kind="frame_end",
            scene_id=str(scene),
            value={"boot": shown.frame_generation.boot, "serial": serial},
        )
    )

    assert store.scene_roots(scene) != []
    assert recorder.dirtied == [scene]
