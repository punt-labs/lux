"""QueryOperations geometry leg + ``GeometryPresent`` wire decode.

``inspect_scene(want_geometry=True)`` proxies the display's painted rects and
narrows them into a discriminated ``SceneGeometry``: present when the reply
carries a usable block, unavailable when the display faults or omits it, and not
requested by default. The rects are display-local truth, read here, never Hub
state.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Self, cast

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_display import HubDisplay
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.client_listing import ClientListing
from punt_lux.operations.display_reply import DisplayFault, DisplayReplied, DisplayReply
from punt_lux.operations.queries import QueryOperations
from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.element import Element as DomainElement
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.painted_geometry import ElementGeometry, FrameGeometry
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.inspect_scope import InspectScope
from punt_lux.wire.operations.query_geometry import (
    GeometryNotRequested,
    GeometryPresent,
    GeometryUnavailable,
)
from punt_lux.wire.operations.query_inspection import SceneInspection

_C1 = Scope.in_process(ConnectionId("c1"))


class _StubPort:
    """A DisplayPort returning a preset reply for the proxied geometry read."""

    _reply: DisplayReply

    def __new__(cls, reply: DisplayReply) -> Self:
        self = super().__new__(cls)
        self._reply = reply
        return self

    def query(self, method: str, params: Mapping[str, object]) -> DisplayReply:
        return self._reply

    def ping(self, wait: float | None) -> DisplayReply:
        return self._reply

    @property
    def is_connected(self) -> bool:
        return True


def _scoped(local_id: str) -> SceneId:
    """The store key ``local_id`` composes to for connection "c1"."""
    return SceneId(ConnectionScopedId.compose(ConnectionId("c1"), local_id))


def _zero_inbox_depth(_connection_id: ConnectionId) -> int:
    """Report every connection's inbox empty; these tests don't exercise it."""
    return 0


def _seed(store: HubDisplay) -> None:
    text = agent_element_factory().element_from_dict(
        {"kind": "text", "id": "t1", "content": "hi"}
    )
    store.show_scene(
        Scope.in_process(ConnectionId("c1")),
        _scoped("s1"),
        [cast("DomainElement", text)],
        ScenePresentation(frame_id="f1", frame_title="F1", layout="single"),
    )


_GEOMETRY_BLOCK = {
    "geometry": {
        "elements": {
            "t1": {
                "rect": {"x": 8.0, "y": 8.0, "width": 120.0, "height": 18.0},
                "paint_sequence": 0,
                "stack_index": 2,
            }
        },
        "anonymous": {
            "separator:1": {
                "rect": {"x": 0.0, "y": 30.0, "width": 100.0, "height": 1.0},
                "paint_sequence": 1,
                "stack_index": 2,
            }
        },
        "frame": {
            "rect": {"x": 0.0, "y": 0.0, "width": 640.0, "height": 480.0},
            "stack_index": 0,
        },
    }
}


def test_geometry_not_requested_by_default() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    clients = factory.clients
    _seed(store)
    ops = QueryOperations(
        store,
        _StubPort(DisplayReplied({})),
        ClientListing(store, clients, Hub(), _zero_inbox_depth),
    )
    result = ops.inspect_scene("s1", _C1)
    assert isinstance(result, SceneInspection)
    assert isinstance(result.geometry, GeometryNotRequested)


def test_geometry_present_carries_element_and_frame_rects() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    clients = factory.clients
    _seed(store)
    ops = QueryOperations(
        store,
        _StubPort(DisplayReplied(_GEOMETRY_BLOCK)),
        ClientListing(store, clients, Hub(), _zero_inbox_depth),
    )
    result = ops.inspect_scene("s1", _C1, InspectScope(want_geometry=True))
    assert isinstance(result, SceneInspection)
    assert result.geometry == GeometryPresent(
        frame=FrameGeometry(
            rect=Rect(x=0.0, y=0.0, width=640.0, height=480.0), stack_index=0
        ),
        elements={
            "t1": ElementGeometry(
                rect=Rect(x=8.0, y=8.0, width=120.0, height=18.0),
                paint_sequence=0,
                stack_index=2,
            )
        },
        anonymous={
            "separator:1": ElementGeometry(
                rect=Rect(x=0.0, y=30.0, width=100.0, height=1.0),
                paint_sequence=1,
                stack_index=2,
            )
        },
    )


def test_geometry_unavailable_when_display_faults() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    clients = factory.clients
    _seed(store)
    ops = QueryOperations(
        store,
        _StubPort(DisplayFault.UNAVAILABLE),
        ClientListing(store, clients, Hub(), _zero_inbox_depth),
    )
    result = ops.inspect_scene("s1", _C1, InspectScope(want_geometry=True))
    assert isinstance(result, SceneInspection)
    assert isinstance(result.geometry, GeometryUnavailable)


def test_geometry_unavailable_when_reply_omits_block() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    clients = factory.clients
    _seed(store)
    ops = QueryOperations(
        store,
        _StubPort(DisplayReplied({"scene_id": "s1"})),
        ClientListing(store, clients, Hub(), _zero_inbox_depth),
    )
    result = ops.inspect_scene("s1", _C1, InspectScope(want_geometry=True))
    assert isinstance(result, SceneInspection)
    assert result.geometry == GeometryUnavailable(
        reason="display reply omitted geometry"
    )


def test_geometry_unavailable_when_a_rect_is_malformed() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    clients = factory.clients
    _seed(store)
    bad = {"geometry": {"elements": {"t1": {"x": "wide"}}, "frame": None}}
    ops = QueryOperations(
        store,
        _StubPort(DisplayReplied(bad)),
        ClientListing(store, clients, Hub(), _zero_inbox_depth),
    )
    result = ops.inspect_scene("s1", _C1, InspectScope(want_geometry=True))
    assert isinstance(result, SceneInspection)
    assert isinstance(result.geometry, GeometryUnavailable)


def test_present_from_block_absent_frame_is_none() -> None:
    present = GeometryPresent.from_block(
        {"elements": {}, "anonymous": {}, "frame": None}
    )
    assert present.frame is None
    assert present.elements == {}
    assert present.anonymous == {}


def test_present_from_block_decodes_the_anonymous_map() -> None:
    present = GeometryPresent.from_block(
        {
            "elements": {},
            "anonymous": {
                "separator:0": {
                    "rect": {"x": 0.0, "y": 5.0, "width": 80.0, "height": 1.0},
                    "paint_sequence": 0,
                    "stack_index": 1,
                }
            },
            "frame": None,
        }
    )
    assert present.elements == {}
    assert present.anonymous["separator:0"].rect.y == 5.0


def test_present_from_block_rejects_non_mapping_elements() -> None:
    with pytest.raises(ValueError, match="'elements' must be a mapping"):
        GeometryPresent.from_block({"elements": [], "anonymous": {}, "frame": None})


def test_present_from_block_rejects_non_mapping_anonymous() -> None:
    with pytest.raises(ValueError, match="'anonymous' must be a mapping"):
        GeometryPresent.from_block({"elements": {}, "anonymous": [], "frame": None})
