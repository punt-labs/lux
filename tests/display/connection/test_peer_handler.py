"""PeerHandler: identity gates, content rules, preemption and the thread's queries."""

from __future__ import annotations

import socket
import ssl
from typing import TYPE_CHECKING, Literal
from unittest.mock import MagicMock

import pytest

from punt_lux.display.connection.arrivals import (
    CallbackMenusArrived,
    ClientDeparted,
    ClientIdentified,
    ManifestArrived,
    MenusArrived,
    QueryAsked,
    SceneArrived,
    ThemeArrived,
)
from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.connection.client_registry import ClientRegistry
from punt_lux.display.connection.connect_gates import ConnectGates
from punt_lux.display.connection.connect_handling import ConnectHandling
from punt_lux.display.connection.connection_queries import ConnectionQueries
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.display_log import DisplayLog
from punt_lux.wire.model import (
    CallbackMenuMessage,
    ConnectMessage,
    HubManifestMessage,
    IntrospectRequest,
    ListScenesRequest,
    MenuMessage,
    PongMessage,
    QueryRequest,
    QueryResponse,
    SceneMessage,
    ThemeMessage,
)
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.connection.frame_handler import FrameDecision
    from punt_lux.wire.model import Message

_HUB = HubId("pembroke", 7)
_OTHER_HUB = HubId("pembroke", 8)
_A = ClientGeneration(1)
_B = ClientGeneration(2)
_NOW = 1234.5


class _Setup:
    """A PeerHandler over real parts, with its sockets, log and error list."""

    def __init__(self) -> None:
        self.errors: list[tuple[str, str, str]] = []
        self.log = DisplayLog()
        self.registry = ClientRegistry()
        self.handler = PeerHandler(
            registry=self.registry,
            connect=ConnectHandling(
                registry=self.registry,
                gates=ConnectGates(),
                record_error=lambda s, m, c: self.errors.append((s, m, c)),
                wall_clock=lambda: 1000.0,
            ),
            queries=ConnectionQueries(
                registry=self.registry, log=self.log, wall_clock=lambda: 1010.0
            ),
            record_error=lambda s, m, c: self.errors.append((s, m, c)),
            clock=lambda: _NOW,
        )
        self._socks: list[socket.socket] = []

    def admit(self, generation: ClientGeneration) -> None:
        ours, theirs = socket.socketpair()
        self._socks += [ours, theirs]
        self.handler.admitted(generation, ours)

    def admit_tls(self, generation: ClientGeneration) -> None:
        """Admit a client whose socket is a TLS one with no peer certificate."""
        tls = MagicMock(spec=ssl.SSLSocket)
        tls.getpeercert.return_value = None
        self.handler.admitted(generation, tls)

    def connect(
        self,
        generation: ClientGeneration,
        hub: HubId = _HUB,
        kind: Literal["hub", "test", "terminal"] = "hub",
    ) -> FrameDecision:
        message = ConnectMessage(
            name="luxd",
            kind=kind,
            hub_id=hub.wire_token,
        )
        return self.handler.handle(generation, message)

    def close(self) -> None:
        for sock in self._socks:
            sock.close()


@pytest.fixture
def peers() -> Iterator[_Setup]:
    setup = _Setup()
    yield setup
    setup.close()


def _scene() -> SceneMessage:
    return SceneMessage(id="s1", elements=[], frame_id="f1")


class TestConnect:
    def test_a_hub_that_connects_is_identified_and_announced(
        self, peers: _Setup
    ) -> None:
        peers.admit(_A)
        decision = peers.connect(_A)
        assert decision.arrivals == (ClientIdentified(_A, _HUB, transport="Local"),)
        assert peers.handler.is_hub(_A)
        assert peers.handler.generation_for_hub(_HUB.wire_token) == _A

    def test_the_instance_id_a_hub_declares_arrives_with_its_identity(
        self, peers: _Setup
    ) -> None:
        peers.admit(_A)
        message = ConnectMessage(
            name="luxd", kind="hub", hub_id=_HUB.wire_token, hub_instance_id="an-id"
        )

        decision = peers.handler.handle(_A, message)

        assert decision.arrivals == (ClientIdentified(_A, _HUB, "an-id", "Local"),)

    def test_a_test_probe_is_identified_but_is_not_a_hub(self, peers: _Setup) -> None:
        peers.admit(_A)
        decision = peers.connect(_A, HubId.stub(), kind="test")
        assert decision.arrivals == ()
        assert not peers.handler.is_hub(_A)
        assert peers.handler.generation_for_hub(HubId.stub().wire_token) is None
        assert [severity for severity, _, _ in peers.errors] == ["warning"]

    def test_a_connect_with_a_blank_name_is_ignored(self, peers: _Setup) -> None:
        peers.admit(_A)
        message = ConnectMessage(name="  ", kind="hub", hub_id=_HUB.wire_token)
        decision = peers.handler.handle(_A, message)
        assert (decision.arrivals, decision.keep_open) == ((), True)
        assert not peers.handler.is_hub(_A)

    def test_a_connect_with_a_malformed_hub_id_is_ignored(self, peers: _Setup) -> None:
        peers.admit(_A)
        message = ConnectMessage(name="luxd", kind="hub", hub_id="no separator")
        peers.handler.handle(_A, message)
        assert not peers.handler.is_hub(_A)

    def test_a_tls_peer_declaring_the_test_kind_is_refused_and_closed(
        self, peers: _Setup
    ) -> None:
        peers.admit_tls(_A)
        decision = peers.connect(_A, HubId.stub(), kind="test")
        assert decision.keep_open is False
        assert not peers.handler.is_hub(_A)
        assert "cross-host test-kind connect refused" in peers.errors[0][1]

    def test_a_tls_peer_whose_certificate_cannot_be_read_is_refused(
        self, peers: _Setup
    ) -> None:
        peers.admit_tls(_A)
        decision = peers.connect(_A)
        assert decision.keep_open is False
        assert not peers.handler.is_hub(_A)
        assert "hostname verification failed" in peers.errors[0][1]

    def test_a_terminal_dial_is_handed_over_and_is_not_a_hub(
        self, peers: _Setup
    ) -> None:
        peers.admit(_A)
        decision = peers.connect(_A, kind="terminal")
        assert (decision.terminal_of, decision.ends) == ((_HUB,), ())
        assert not peers.handler.is_hub(_A)

    @pytest.mark.parametrize("kind", ["hub", "test"])
    def test_no_other_kind_of_client_gets_a_terminal_stream(
        self, peers: _Setup, kind: Literal["hub", "test"]
    ) -> None:
        peers.admit(_A)
        assert peers.connect(_A, kind=kind).terminal_of == ()

    def test_a_tls_peer_that_fails_verification_gets_no_terminal_stream(
        self, peers: _Setup
    ) -> None:
        peers.admit_tls(_A)
        decision = peers.connect(_A, kind="terminal")
        assert (decision.terminal_of, decision.keep_open) == ((), False)

    def test_a_second_hub_with_the_same_identity_preempts_the_first(
        self, peers: _Setup
    ) -> None:
        peers.admit(_A)
        peers.admit(_B)
        peers.connect(_A)
        decision = peers.connect(_B)
        assert decision.ends == (_A,)

    def test_reconnecting_on_the_same_connection_preempts_nothing(
        self, peers: _Setup
    ) -> None:
        peers.admit(_A)
        peers.connect(_A)
        assert peers.connect(_A).ends == ()

    def test_hubs_with_different_identities_coexist(self, peers: _Setup) -> None:
        peers.admit(_A)
        peers.admit(_B)
        peers.connect(_A)
        assert peers.connect(_B, _OTHER_HUB).ends == ()


class TestScenes:
    def test_a_scene_from_a_hub_arrives_with_its_hub_and_arrival_time(
        self, peers: _Setup
    ) -> None:
        peers.admit(_A)
        peers.connect(_A)
        scene = _scene()
        decision = peers.handler.handle(_A, scene)
        assert decision.arrivals == (SceneArrived(_A, _HUB, scene, _NOW),)

    def test_a_scene_from_an_unidentified_client_closes_the_connection(
        self, peers: _Setup
    ) -> None:
        peers.admit(_A)
        decision = peers.handler.handle(_A, _scene())
        assert (decision.arrivals, decision.keep_open) == ((), False)
        assert "unidentified" in peers.errors[0][1]

    def test_a_scene_from_a_test_probe_closes_the_connection(
        self, peers: _Setup
    ) -> None:
        peers.admit(_A)
        peers.connect(_A, HubId.stub(), kind="test")
        decision = peers.handler.handle(_A, _scene())
        assert (decision.arrivals, decision.keep_open) == ((), False)
        assert "test-kind" in peers.errors[-1][1]


class TestContent:
    @pytest.mark.parametrize(
        "message",
        [
            MenuMessage(menus=[]),
            CallbackMenuMessage(submenus=[]),
            ThemeMessage(theme="light"),
        ],
    )
    def test_content_from_an_unidentified_client_is_dropped_and_recorded(
        self, peers: _Setup, message: Message
    ) -> None:
        peers.admit(_A)
        decision = peers.handler.handle(_A, message)
        assert (decision.arrivals, decision.keep_open) == ((), True)
        assert type(message).__name__ in peers.errors[0][1]

    def test_menus_theme_and_callback_menus_arrive_with_their_hub(
        self, peers: _Setup
    ) -> None:
        peers.admit(_A)
        peers.connect(_A)
        menus, callbacks, theme = (
            MenuMessage(menus=[]),
            CallbackMenuMessage(submenus=[]),
            ThemeMessage(theme="light"),
        )
        arrivals = [
            peers.handler.handle(_A, message).arrivals[0]
            for message in (menus, callbacks, theme)
        ]
        assert arrivals == [
            MenusArrived(_HUB, menus),
            CallbackMenusArrived(_HUB, callbacks, _A),
            ThemeArrived(_HUB, theme),
        ]


class TestManifest:
    def test_test_peer_cannot_supply_inventory(self, peers: _Setup) -> None:
        peers.admit(_A)
        message = CallbackMenuMessage([], inventory=())
        assert not peers.handler.handle(_A, message).arrivals
        peers.connect(_A, kind="test")
        assert not peers.handler.handle(_A, message).arrivals

    def test_a_hubs_manifest_names_every_live_hub(self, peers: _Setup) -> None:
        peers.admit(_A)
        peers.admit(_B)
        peers.connect(_A)
        peers.connect(_B, _OTHER_HUB)
        decision = peers.handler.handle(_A, HubManifestMessage(scene_ids=("s1",)))
        assert decision.arrivals == (
            ManifestArrived(_HUB, frozenset({"s1"}), frozenset({_HUB, _OTHER_HUB})),
        )

    def test_a_manifest_from_a_test_probe_is_ignored_and_recorded(
        self, peers: _Setup
    ) -> None:
        peers.admit(_A)
        peers.connect(_A, HubId.stub(), kind="test")
        decision = peers.handler.handle(_A, HubManifestMessage(scene_ids=()))
        assert (decision.arrivals, decision.keep_open) == ((), True)
        assert "non-hub" in peers.errors[-1][1]


class TestQueries:
    def test_list_clients_is_answered_on_the_spot(self, peers: _Setup) -> None:
        peers.admit(_A)
        peers.connect(_A)
        decision = peers.handler.handle(_A, QueryRequest(id=8, method="list_clients"))
        assert decision.arrivals == ()
        (reply,) = decision.replies
        assert isinstance(reply, QueryResponse)
        assert reply.id == 8
        assert reply.result["clients"] == [
            {"connection_id": 1, "name": "luxd", "connected_seconds": 10.0}
        ]

    def test_list_errors_reports_what_was_recorded(self, peers: _Setup) -> None:
        peers.log.record_error("error", "boom", "ctx")
        decision = peers.handler.handle(_A, QueryRequest(id=1, method="list_errors"))
        (reply,) = decision.replies
        assert isinstance(reply, QueryResponse)
        assert reply.result["errors"][0]["message"] == "boom"

    def test_list_recent_events_reports_what_was_recorded(self, peers: _Setup) -> None:
        peers.log.record_event({"element_id": "b"})
        decision = peers.handler.handle(
            _A, QueryRequest(id=1, method="list_recent_events", params={"count": 1})
        )
        (reply,) = decision.replies
        assert isinstance(reply, QueryResponse)
        assert reply.result["events"] == [{"element_id": "b"}]

    def test_a_negative_count_is_an_error_response_not_a_fault(
        self, peers: _Setup
    ) -> None:
        decision = peers.handler.handle(
            _A, QueryRequest(id=9, method="list_errors", params={"count": -1})
        )
        (reply,) = decision.replies
        assert isinstance(reply, QueryResponse)
        assert reply.id == 9
        assert reply.error is not None

    @pytest.mark.parametrize(
        "request_message",
        [
            IntrospectRequest(scene_id="s1"),
            ListScenesRequest(),
        ],
    )
    def test_every_other_query_waits_for_the_render_thread(
        self,
        peers: _Setup,
        request_message: IntrospectRequest | ListScenesRequest | QueryRequest,
    ) -> None:
        decision = peers.handler.handle(_A, request_message)
        assert decision.replies == ()
        assert decision.arrivals == (QueryAsked(_A, request_message),)

    def test_only_an_identified_hub_can_supply_a_room(self, peers: _Setup) -> None:
        request = QueryRequest(id=7, method="screenshot", params={"room_id": "blue"})
        peers.admit(_A)
        refused = peers.handler.handle(_A, request)
        assert not refused.arrivals
        (reply,) = refused.replies
        assert isinstance(reply, QueryResponse) and reply.error and not reply.result
        peers.connect(_A)
        assert peers.handler.handle(_A, request).arrivals == (QueryAsked(_A, request),)
        peers.admit(_B)
        peers.connect(_B, kind="test")
        assert not peers.handler.handle(_B, request).arrivals

    def test_a_message_that_means_nothing_to_a_display_is_ignored(
        self, peers: _Setup
    ) -> None:
        decision = peers.handler.handle(_A, PongMessage(ts=1.0))
        assert (decision.replies, decision.arrivals, decision.keep_open) == (
            (),
            (),
            True,
        )


class TestDeparture:
    def test_a_departing_hub_is_reported_with_its_identity_and_forgotten(
        self, peers: _Setup
    ) -> None:
        peers.admit(_A)
        peers.connect(_A)
        assert peers.handler.departed(_A) == (ClientDeparted(_A, _HUB),)
        assert not peers.handler.is_hub(_A)
        assert peers.handler.generation_for_hub(_HUB.wire_token) is None

    def test_a_client_that_left_before_identifying_has_no_hub(
        self, peers: _Setup
    ) -> None:
        peers.admit(_A)
        assert peers.handler.departed(_A) == (ClientDeparted(_A, None),)
