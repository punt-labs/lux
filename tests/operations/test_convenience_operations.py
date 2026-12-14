"""ConvenienceOperations compose an element tree and delegate to render."""

from __future__ import annotations

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_display import HubDisplay
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.conveniences import ConvenienceOperations
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations import (
    OpError,
    RenderDashboardRequest,
    RenderTableRequest,
    SceneShown,
)

_CONNECTION = ConnectionId("local")
_LOCAL = Scope.in_process(_CONNECTION)


def _scoped(local_id: str) -> SceneId:
    """The store key ``local_id`` composes to for the ``_LOCAL`` scope."""
    return SceneId(ConnectionScopedId.compose(_CONNECTION, local_id))


class _Recorder:
    def __init__(self) -> None:
        self.dirtied: list[SceneId] = []

    def mark_dirty(self, scene_id: SceneId) -> None:
        self.dirtied.append(scene_id)

    def mark_menus(self) -> None:  # pragma: no cover - unused here
        pass


def _conveniences(store: HubDisplay) -> ConvenienceOperations:
    deps = SceneOperationsDeps(store, _Recorder(), hub_element_factory, Hub())
    return ConvenienceOperations(SceneOperations(deps))


def test_render_table_installs_a_table_element() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    request = RenderTableRequest.parse(
        {"scene_id": "tbl", "columns": ["A"], "rows": [["x"]]}
    )
    result = _conveniences(store).render_table(request, scope=_LOCAL)
    assert isinstance(result, SceneShown)
    table = store.resolve(_scoped("tbl"), ElementId("table"))
    assert table.kind == "table"


def test_render_dashboard_installs_metric_and_table_sections() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    request = RenderDashboardRequest.parse(
        {
            "scene_id": "dash",
            "metrics": [{"label": "Total", "value": "42"}],
            "table_columns": ["Name"],
            "table_rows": [["a"]],
        }
    )
    result = _conveniences(store).render_dashboard(request, scope=_LOCAL)
    assert isinstance(result, SceneShown)
    assert store.resolve(_scoped("dash"), ElementId("metrics-row")).kind == "group"
    assert store.resolve(_scoped("dash"), ElementId("dashboard-table")).kind == "table"


def test_render_table_rejects_a_bad_filter_shape_without_raising() -> None:
    # The composition's fail-loud guards raise ValueError; render_table must fold
    # that into an OpError (no traceback out of show_table), like the render path.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    request = RenderTableRequest.parse(
        {
            "scene_id": "tbl",
            "columns": ["A"],
            "rows": [["x"]],
            "filters": [{"type": "slider", "column": 0}],  # unknown filter type
        }
    )
    result = _conveniences(factory.display).render_table(request, scope=_LOCAL)
    assert isinstance(result, OpError)
    assert result.code == "rejected"
    assert "unknown table filter type" in result.reason


def test_render_table_passes_an_op_error_straight_through() -> None:
    error = OpError(code="invalid_request", reason="bad")
    assert (
        _conveniences(
            HubStoreFactory(GraceSetting(GracePeriod.default())).display
        ).render_table(error, scope=_LOCAL)
        is error
    )


def test_render_dashboard_passes_an_op_error_straight_through() -> None:
    error = OpError(code="invalid_request", reason="bad")
    assert (
        _conveniences(
            HubStoreFactory(GraceSetting(GracePeriod.default())).display
        ).render_dashboard(error, scope=_LOCAL)
        is error
    )


def _table(scene: str, **declaration: object) -> RenderTableRequest | OpError:
    return RenderTableRequest.parse(
        {
            "scene_id": scene,
            "columns": ["A"],
            "rows": [["x"]],
            "frame": {"frame_id": "board", **declaration},
        }
    )


def test_a_table_into_a_frame_declared_differently_is_refused() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    conveniences = _conveniences(store)
    first = conveniences.render_table(_table("t1"), scope=_LOCAL)

    refused = conveniences.render_table(_table("t2", end_action="none"), scope=_LOCAL)

    assert isinstance(first, SceneShown)
    assert isinstance(refused, OpError)
    assert refused.code == "rejected"
    assert "frame 'board' declares" in refused.reason


def test_a_table_into_a_frame_declared_the_same_is_accepted() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    conveniences = _conveniences(store)
    conveniences.render_table(_table("t1", end_action="none"), scope=_LOCAL)

    joined = conveniences.render_table(_table("t2", end_action="none"), scope=_LOCAL)

    assert isinstance(joined, SceneShown)


def test_a_table_declaring_owner_without_owned_is_invalid() -> None:
    result = _table("t1", end_action="owner")

    assert isinstance(result, OpError)
    assert result.code == "invalid_request"


def test_a_dashboard_carries_its_frame_declaration() -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    conveniences = _conveniences(store)
    request = RenderDashboardRequest.parse(
        {
            "scene_id": "d1",
            "metrics": [{"label": "Total", "value": "1"}],
            "frame": {"frame_id": "board", "end_action": "none"},
        }
    )
    assert not isinstance(request, OpError)
    conveniences.render_dashboard(request, scope=_LOCAL)

    refused = conveniences.render_table(_table("t1"), scope=_LOCAL)

    assert isinstance(refused, OpError)
    assert "frame_end_action='none'" in refused.reason
