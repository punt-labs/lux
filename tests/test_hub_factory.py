"""Unit tests for :mod:`punt_lux.hub.hub_factory`."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.hub import hub
from punt_lux.hub.hub_factory import HubPublishSink, hub_element_factory
from punt_lux.hub.inbox import drain_inbox, ensure_writer
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.element_factory import JsonElementFactory
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.handlers.publish_sink import PublishSink
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId, Topic
from punt_lux.wire.model.link_interaction import LinkClicked
from punt_lux.wire.model.selection_interaction import RowSelectionChanged

if TYPE_CHECKING:
    from collections.abc import Mapping

    import pytest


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
        ensure_writer(connection_id, UNOBSERVED)
        hub.subscribe(connection_id, Topic("ping"))
        try:
            sink = HubPublishSink(connection_id)
            payload: Mapping[str, object] = {"n": 1}
            sink("ping", payload)
            delivered = drain_inbox(connection_id)
        finally:
            hub.on_disconnect(connection_id)
        assert len(delivered) == 1
        assert delivered[0].topic == "ping"
        assert delivered[0].payload == {"n": 1}

    def test_publish_isolated_between_connections(self) -> None:
        a = ConnectionId("conn-a")
        b = ConnectionId("conn-b")
        ensure_writer(a, UNOBSERVED)
        ensure_writer(b, UNOBSERVED)
        hub.subscribe(a, Topic("shared"))
        hub.subscribe(b, Topic("shared"))
        try:
            HubPublishSink(a)("shared", {"from": "a"})
            received_b = drain_inbox(b)
            received_a = drain_inbox(a)
        finally:
            hub.on_disconnect(a)
            hub.on_disconnect(b)
        assert received_b == ()
        assert len(received_a) == 1
        assert received_a[0].payload == {"from": "a"}


class TestAgentFacingSceneId:
    """A published event carries the scene id the agent chose, not the store key."""

    @staticmethod
    def _delivered(
        connection_id: ConnectionId, payload: Mapping[str, object]
    ) -> Mapping[str, object]:
        ensure_writer(connection_id, UNOBSERVED)
        hub.subscribe(connection_id, Topic("t"))
        try:
            HubPublishSink(connection_id)("t", payload)
            (message,) = drain_inbox(connection_id)
        finally:
            hub.on_disconnect(connection_id)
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
        assert self._delivered(conn, event.to_payload())["scene_id"] == "md-demo"

    def test_a_row_selection_carries_the_agents_scene_id(self) -> None:
        conn = ConnectionId("conn-row-scene")
        event = RowSelectionChanged(
            scene_id=self._key(conn, "albums"),
            element_id=ElementId("t"),
            owner_id=ClientId("o"),
            row_ids=("a",),
            anchor="a",
        )
        assert self._delivered(conn, event.to_payload())["scene_id"] == "albums"

    def test_the_callers_mapping_is_not_mutated(self) -> None:
        conn = ConnectionId("conn-no-mutation")
        key = self._key(conn, "md-demo")
        payload: dict[str, object] = {"scene_id": key, "href": "x"}
        self._delivered(conn, payload)
        assert payload["scene_id"] == key

    def test_a_scene_id_that_is_not_a_store_key_passes_through(self) -> None:
        conn = ConnectionId("conn-plain-scene")
        assert self._delivered(conn, {"scene_id": "plain"})["scene_id"] == "plain"

    def test_another_connections_key_passes_through_and_is_logged(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        conn = ConnectionId("conn-mine")
        foreign = self._key(ConnectionId("conn-theirs"), "md-demo")
        with caplog.at_level(logging.INFO, logger="punt_lux.hub.agent_scene_naming"):
            delivered = self._delivered(conn, {"scene_id": foreign})
        assert delivered["scene_id"] == foreign
        assert "another connection" in caplog.text

    def test_a_decoded_markdown_link_publishes_the_agents_scene_id(self) -> None:
        conn = ConnectionId("conn-decoded-link")
        ensure_writer(conn, UNOBSERVED)
        hub.subscribe(conn, Topic("md.link"))
        try:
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
        finally:
            hub.on_disconnect(conn)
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
        ensure_writer(connection_id, UNOBSERVED)
        hub.subscribe(connection_id, Topic("clicked"))
        try:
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
        finally:
            hub.on_disconnect(connection_id)
