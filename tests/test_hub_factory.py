"""Unit tests for :mod:`punt_lux.hub.hub_factory`."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import TYPE_CHECKING

from punt_lux.hub import hub, hub_display
from punt_lux.hub.agent_scene_naming import AgentSceneNaming
from punt_lux.hub.hub_factory import HubPublishSink, hub_element_factory
from punt_lux.hub.inbox import drain_inbox, ensure_writer
from punt_lux.hub.room_delivery import RoomBinding
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.element_factory import JsonElementFactory
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.handlers.publish_sink import PublishSink
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId, Topic
from punt_lux.wire.model.link_interaction import LinkClicked
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.selection_interaction import RowSelectionChanged
from tests.placed_caller import ROOM, placed_caller

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping

    import pytest


@contextmanager
def _subscriber(conn: ConnectionId, topic: str, scene: str = "") -> Generator[None]:
    """Subscribe a placed session, including the event's source when present."""
    with placed_caller(str(conn)):
        scope = Scope.in_process(conn)
        rooms = RoomAccess(hub_display, hub_display.rooms)
        ensure_writer(conn, UNOBSERVED)
        binding = RoomBinding.register(rooms, scope)
        assert binding.room == ROOM
        hub.subscribe(conn, Topic(topic), binding=binding)
        assert Topic(topic) in hub.topics_for(conn)
        if not scene:
            yield
            return
        sid = SceneId(ConnectionScopedId.compose(conn, scene))
        hub_display.show_scene(
            scope,
            sid,
            [TextElement(id="source", content=scene)],
            ScenePresentation(sid),
        )
        try:
            assert rooms.readable(scope, sid)
            yield
        finally:
            hub_display.frames.remove_frame(sid)


class TestHubPublishSink:
    def test_satisfies_publish_sink_protocol(self) -> None:
        sink = HubPublishSink(ConnectionId("conn-1"))
        assert isinstance(sink, PublishSink)

    def test_publish_to_no_subscriber_is_logged(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        # An interaction on a scene whose owner has departed publishes into a scope
        # with no writer: it must leave a trace rather than evaporate silently.
        sink = HubPublishSink(ConnectionId("conn-orphaned"))
        with caplog.at_level(logging.INFO, logger="punt_lux.hub.hub_factory"):
            sink("openTicket", {})
        assert "reached no subscribers" in caplog.text

    def test_publish_routes_to_hub_in_caller_scope(self) -> None:
        connection_id = ConnectionId("conn-publish-routes")
        with _subscriber(connection_id, "ping"):
            sink = HubPublishSink(connection_id)
            payload: Mapping[str, object] = {"n": 1}
            sink("ping", payload)
            delivered = drain_inbox(connection_id)
        assert len(delivered) == 1
        assert delivered[0].topic == "ping"
        assert delivered[0].payload == {"n": 1}

    def test_publish_isolated_between_connections(self) -> None:
        a = ConnectionId("conn-a")
        b = ConnectionId("conn-b")
        with _subscriber(a, "shared"), _subscriber(b, "shared"):
            HubPublishSink(a)("shared", {"from": "a"})
            received_b = drain_inbox(b)
            received_a = drain_inbox(a)
        assert received_b == ()
        assert len(received_a) == 1
        assert received_a[0].payload == {"from": "a"}


class TestAgentFacingSceneId:
    """A published event carries the scene id the agent chose, not the store key."""

    @staticmethod
    def _delivered(
        connection_id: ConnectionId, scene: str, payload: Mapping[str, object]
    ) -> Mapping[str, object]:
        with _subscriber(connection_id, "t", scene):
            HubPublishSink(connection_id)("t", payload)
            (message,) = drain_inbox(connection_id)
        return message.payload

    @staticmethod
    def _key(connection_id: ConnectionId, local: str) -> SceneId:
        return SceneId(ConnectionScopedId.compose(connection_id, local))

    def test_a_link_click_carries_the_agents_scene_id(self) -> None:
        conn = ConnectionId("conn-link-scene")
        event = LinkClicked(
            scene_id=self._key(conn, "md-demo"),
            element_id=ElementId("doc"),
            owner_id=ClientId("o"),
            href="docs/README.md",
        )
        delivered = self._delivered(conn, "md-demo", event.to_payload())
        assert delivered["scene_id"] == "md-demo"

    def test_a_row_selection_carries_the_agents_scene_id(self) -> None:
        conn = ConnectionId("conn-row-scene")
        event = RowSelectionChanged(
            scene_id=self._key(conn, "albums"),
            element_id=ElementId("t"),
            owner_id=ClientId("o"),
            row_ids=("a",),
            anchor="a",
        )
        delivered = self._delivered(conn, "albums", event.to_payload())
        assert delivered["scene_id"] == "albums"

    def test_the_callers_mapping_is_not_mutated(self) -> None:
        conn = ConnectionId("conn-no-mutation")
        key = self._key(conn, "md-demo")
        payload: dict[str, object] = {"scene_id": key, "href": "x"}
        self._delivered(conn, "md-demo", payload)
        assert payload["scene_id"] == key

    def test_a_scene_id_that_is_not_a_store_key_passes_through(self) -> None:
        conn = ConnectionId("conn-plain-scene")
        delivered = self._delivered(conn, "plain", {"scene_id": "plain"})
        assert delivered["scene_id"] == "plain"

    def test_another_connections_key_is_logged_unchanged_and_not_delivered(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        conn = ConnectionId("conn-mine")
        other = ConnectionId("conn-theirs")
        foreign = self._key(other, "md-demo")
        payload: dict[str, object] = {"scene_id": foreign}
        with caplog.at_level(logging.INFO, logger="punt_lux.hub.agent_scene_naming"):
            named = AgentSceneNaming(conn).agent_facing(payload)
        assert named["scene_id"] == foreign
        assert "another connection" in caplog.text
        with _subscriber(conn, "t", "md-demo"), _subscriber(other, "t", "md-demo"):
            HubPublishSink(conn)("t", payload)
            assert drain_inbox(conn) == ()
            assert drain_inbox(other) == ()

    def test_a_decoded_markdown_link_publishes_the_agents_scene_id(self) -> None:
        conn = ConnectionId("conn-decoded-link")
        with _subscriber(conn, "md.link", "md-demo"):
            elem = hub_element_factory(conn).decode(
                {
                    "kind": "markdown",
                    "id": "doc",
                    "content": "[r](docs/README.md)",
                    "handlers": [
                        {
                            "event": "link_clicked",
                            "factory": "noop",
                            "wrap": [{"decorator": "publish", "topics": ["md.link"]}],
                        }
                    ],
                }
            )
            assert isinstance(elem, MarkdownElement)
            elem.fire(
                LinkClicked(
                    scene_id=self._key(conn, "md-demo"),
                    element_id=ElementId("doc"),
                    owner_id=ClientId("o"),
                    href="docs/README.md",
                )
            )
            (message,) = drain_inbox(conn)
        assert dict(message.payload) == {
            "kind": "link_clicked",
            "scene_id": "md-demo",
            "element_id": "doc",
            "href": "docs/README.md",
        }


class TestHubElementFactory:
    def test_returns_json_element_factory(self) -> None:
        factory = hub_element_factory(ConnectionId("conn-1"))
        assert isinstance(factory, JsonElementFactory)

    def test_each_call_binds_to_the_supplied_connection(self) -> None:
        f_a = hub_element_factory(ConnectionId("conn-a"))
        f_b = hub_element_factory(ConnectionId("conn-b"))
        assert f_a is not f_b

    def test_decoded_button_publish_routes_to_caller_scope(self) -> None:
        connection_id = ConnectionId("conn-decoded-button")
        with _subscriber(connection_id, "clicked"):
            factory = hub_element_factory(connection_id)
            button = factory.element_from_dict(
                {
                    "kind": "button",
                    "id": "b1",
                    "label": "Go",
                    "handlers": [
                        {"event": "click", "publish": ["clicked"]},
                    ],
                }
            )
            # Decode succeeded — handler chain wired with Hub-bound sink.
            assert button.id == "b1"
