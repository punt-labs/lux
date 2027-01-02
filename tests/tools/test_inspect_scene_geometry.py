"""The MCP ``inspect_scene`` tool carries painted geometry when asked.

Drives the real ``inspect_scene`` tool with ``want_geometry=True`` over a seeded
Hub store and a stub display client that returns a geometry block, so the whole
tool → operations → display-proxy → decode path is exercised and the Z-order wire
shape is locked at the MCP surface.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast

from punt_lux.hub import hub
from punt_lux.hub.callback_hold import CallbackRouter
from punt_lux.hub.callback_menu import CallbackMenuReplica
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_display import HubDisplay
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.inbox import bind_inbox, ensure_writer, inbox_depth_for
from punt_lux.hub.menu_registry import HubMenuRegistry
from punt_lux.hub.peripherals import DISPLAY, peripherals
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations import Operations
from punt_lux.operations.display_connection import HubDisplayConnection
from punt_lux.operations.operations_deps import OperationsDeps
from punt_lux.operations.ports import HubPorts
from punt_lux.tools import read_tools
from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.element import Element as DomainElement
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.painted_geometry import ElementGeometry, FrameGeometry
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.query_geometry import GeometryPresent
from punt_lux.wire.operations.query_inspection import SceneInspection
from tests.dial_double import fake_dial

if TYPE_CHECKING:
    import pytest

    from punt_lux.hub.dial_ref import DialRef

_GEOMETRY_REPLY: dict[str, object] = {
    "scene_id": "s1",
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
    },
}


class _Reply:
    """A display query response: no error, the geometry reply as its result."""

    error: None
    result: dict[str, object]
    __slots__ = ("error", "result")

    def __new__(cls, result: dict[str, object]) -> Self:
        self = super().__new__(cls)
        self.error = None
        self.result = result
        return self


class _StubClient:
    """A display client whose ``query`` returns the seeded geometry reply."""

    __slots__ = ()

    @property
    def connection_id(self) -> str:
        return "geometry-stub-dial"

    @property
    def dial(self) -> DialRef:
        """The dial a failed request would name; the stub has no real one."""
        return fake_dial()

    def query(self, method: str, params: dict[str, object]) -> _Reply:
        return _Reply(_GEOMETRY_REPLY)


class _NullReplicator:
    """A ``DirtyMarker`` that ignores every push — the tool test never renders."""

    __slots__ = ()

    def mark_dirty(self, scene_id: SceneId) -> None:
        """Ignore the dirty mark — no display to replicate to."""

    def mark_menus(self) -> None:
        """Ignore the menu mark — no display to replicate to."""

    @property
    def disconnected_delay(self) -> float:
        return 0.0


def _seed(store: HubDisplay) -> None:
    # Seeded under "local" — the default MCP session key (tools/server.py) —
    # so the tool's own caller-scoped composition finds it (DES-086).
    text = agent_element_factory().element_from_dict(
        {"kind": "text", "id": "t1", "content": "hi"}
    )
    store.show_scene(
        Scope.in_process(ConnectionId("local")),
        SceneId(ConnectionScopedId.compose(ConnectionId("local"), "s1")),
        [cast("DomainElement", text)],
        ScenePresentation(frame_id="f1", frame_title="F1", layout="single"),
    )


def test_inspect_scene_tool_carries_z_order_geometry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    _seed(store)
    ops = Operations(
        OperationsDeps(
            store,
            _NullReplicator(),
            rooms="pre_cutover",
            lifecycle=lifecycle,
            clients=clients,
            hub=hub,
            menu_registry=HubMenuRegistry(clients),
            callback_router=CallbackRouter(clients),
            callback_menus=CallbackMenuReplica(clients),
            ports=HubPorts(
                element_factory=hub_element_factory,
                ensure_writer=ensure_writer,
                bind_inbox=bind_inbox,
                inbox_depth=inbox_depth_for,
                display_port=HubDisplayConnection(
                    is_running=lambda: True, clients=peripherals.require(DISPLAY)
                ),
            ),
        ).concerns()
    )
    monkeypatch.setattr("punt_lux.tools.tools.OPERATIONS", ops)
    monkeypatch.setattr(peripherals.require(DISPLAY), "asks", _StubClient)

    result = read_tools.inspect_scene("s1", want_geometry=True)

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
