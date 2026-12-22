"""A log shown and appended to through the real Hub operations."""

from __future__ import annotations

from time import perf_counter
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.element_index import UnknownSceneError
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_display import HubDisplay
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations import OpError, RenderRequest, SceneShown, UpdateRequest

if TYPE_CHECKING:
    from punt_lux.wire.model.ids import SceneId as SceneIdType

_CONNECTION = ConnectionId("local")
_LOCAL = Scope.in_process(_CONNECTION)


class _Recorder:
    def __init__(self) -> None:
        self.dirtied: list[SceneIdType] = []

    def mark_dirty(self, scene_id: SceneIdType) -> None:
        self.dirtied.append(scene_id)

    def mark_menus(self) -> None:
        """Unused here."""


def _scoped(local_id: str) -> SceneId:
    return SceneId(ConnectionScopedId.compose(_CONNECTION, local_id))


def _ops(store: HubDisplay) -> SceneOperations:
    deps = SceneOperationsDeps(store, _Recorder(), hub_element_factory, Hub())
    return SceneOperations(deps)


def _shown_log(count: int) -> tuple[HubDisplay, SceneOperations]:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    ops = _ops(store)
    lines = [{"level": "info", "text": f"line {i}"} for i in range(count)]
    request = RenderRequest.parse(
        {
            "scene_id": "s1",
            "elements": [{"kind": "log", "id": "log", "lines": lines}],
        }
    )
    assert isinstance(ops.render(request, scope=_LOCAL), SceneShown)
    return store, ops


def _log(store: HubDisplay) -> LogElement:
    log = store.resolve(_scoped("s1"), ElementId("log"))
    assert isinstance(log, LogElement)
    return log


def test_an_append_patch_extends_the_stored_log() -> None:
    store, ops = _shown_log(10_000)
    request = UpdateRequest.parse(
        [{"id": "log", "set": {"append_lines": [{"level": "error", "text": "boom"}]}}]
    )
    assert isinstance(ops.update("s1", request, scope=_LOCAL), SceneShown)
    log = _log(store)
    assert len(log.lines) == 10_001
    assert log.lines[-1].level == "error"


def test_a_bad_appended_level_is_rejected_and_the_log_is_untouched() -> None:
    store, ops = _shown_log(3)
    request = UpdateRequest.parse(
        [{"id": "log", "set": {"append_lines": [{"level": "loud", "text": "x"}]}}]
    )
    result = ops.update("s1", request, scope=_LOCAL)
    assert isinstance(result, OpError)
    assert len(_log(store).lines) == 3


def test_an_appended_line_with_an_unknown_key_is_rejected() -> None:
    store, ops = _shown_log(3)
    line = {"text": "disk full", "severity": "error"}
    request = UpdateRequest.parse([{"id": "log", "set": {"append_lines": [line]}}])
    result = ops.update("s1", request, scope=_LOCAL)
    assert isinstance(result, OpError)
    assert "severity" in result.reason
    assert len(_log(store).lines) == 3


def test_an_append_to_a_big_log_does_not_copy_the_lines_it_already_holds() -> None:
    store, ops = _shown_log(50_000)
    request = UpdateRequest.parse(
        [{"id": "log", "set": {"append_lines": [{"text": "one more"}]}}]
    )
    started = perf_counter()
    for _ in range(20):
        ops.update("s1", request, scope=_LOCAL)
    per_append = (perf_counter() - started) / 20
    assert len(_log(store).lines) == 50_000  # capped at max_lines: oldest dropped
    # A catastrophic-regression guard only: copying 50k lines takes ~100 ms+.
    assert per_append < 0.05


def _nested_log(count: int) -> tuple[HubDisplay, SceneOperations]:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    ops = _ops(store)
    lines = [{"level": "info", "text": f"line {i}"} for i in range(count)]
    log = {"kind": "log", "id": "log", "lines": lines}
    request = RenderRequest.parse(
        {
            "scene_id": "s1",
            "elements": [
                {"kind": "group", "id": "g", "children": [log]},
            ],
        }
    )
    assert isinstance(ops.render(request, scope=_LOCAL), SceneShown)
    return store, ops


@pytest.mark.slow
def test_an_append_to_a_nested_big_log_is_not_re_serialized_in_full() -> None:
    store, ops = _nested_log(50_000)
    request = UpdateRequest.parse(
        [{"id": "log", "set": {"append_lines": [{"text": "one more"}]}}]
    )
    started = perf_counter()
    for _ in range(20):
        assert isinstance(ops.update("s1", request, scope=_LOCAL), SceneShown)
    per_append = (perf_counter() - started) / 20
    assert len(_log(store).lines) == 50_000
    # Walking 50k encoded lines per write costs 50 ms and more; checked it is ~10 ms.
    assert per_append < 0.03


def test_two_appends_in_one_update_both_land() -> None:
    store, ops = _shown_log(2)
    request = UpdateRequest.parse(
        [
            {"id": "log", "set": {"append_lines": [{"text": "a"}]}},
            {"id": "log", "set": {"append_lines": [{"text": "b"}]}},
        ]
    )
    assert isinstance(ops.update("s1", request, scope=_LOCAL), SceneShown)
    assert [line.text for line in _log(store).lines][-2:] == ["a", "b"]


def test_show_renders_a_valid_log_and_the_scene_is_stored() -> None:
    store, _ = _shown_log(3)
    assert len(_log(store).lines) == 3


def test_show_refuses_a_log_with_no_capacity_and_stores_nothing() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    request = RenderRequest.parse(
        {
            "scene_id": "s1",
            "elements": [{"kind": "log", "id": "log", "lines": ["a"], "max_lines": 0}],
        }
    )
    outcome = _ops(store).render(request, scope=_LOCAL)
    assert isinstance(outcome, OpError)
    with pytest.raises(UnknownSceneError):
        store.resolve(_scoped("s1"), ElementId("log"))
