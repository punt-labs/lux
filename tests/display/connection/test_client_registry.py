"""ClientRegistry: who is connected, by generation, and who declared which Hub."""

from __future__ import annotations

from typing import Literal

from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.connection.client_registry import ClientRegistry
from punt_lux.display.connection.peer_identity import PeerIdentity
from punt_lux.wire.model.identity import HubId

_HUB = HubId("pembroke", 123)
_HUB_B = HubId("orsett", 456)
_A = ClientGeneration(1)
_B = ClientGeneration(2)


def _identity(
    hub: HubId = _HUB,
    kind: Literal["hub", "test"] = "hub",
    name: str = "lux-mcp",
    connect_time: float = 0.0,
) -> PeerIdentity:
    return PeerIdentity(kind=kind, name=name, hub=hub, connect_time=connect_time)


def test_an_admitted_client_has_its_socket_and_no_identity() -> None:
    registry = ClientRegistry()
    sock = object()

    registry.admit(_A, sock)  # type: ignore[arg-type]  # test double

    assert (registry.sock_of(_A), registry.identity_of(_A)) == (sock, None)


def test_identify_records_kind_name_hub_and_connect_time() -> None:
    registry = ClientRegistry()

    registry.identify(_A, _identity(name="lux-mcp", connect_time=1.5))

    assert registry.identity_of(_A) == PeerIdentity("hub", "lux-mcp", _HUB, 1.5)


def test_a_client_that_never_identified_is_not_a_hub() -> None:
    assert not ClientRegistry().is_hub(_A)


def test_hub_generation_finds_the_connection_declaring_the_hub() -> None:
    registry = ClientRegistry()
    registry.identify(_A, _identity())

    assert registry.hub_generation(_HUB) == _A


def test_hub_generation_ignores_a_test_probe_with_the_same_hub() -> None:
    registry = ClientRegistry()
    registry.identify(_A, _identity(kind="test"))

    assert registry.hub_generation(_HUB) is None


def test_hub_generation_of_an_absent_hub_is_none() -> None:
    assert ClientRegistry().hub_generation(_HUB) is None


def test_hub_generation_distinguishes_two_hubs_sharing_a_name() -> None:
    registry = ClientRegistry()
    registry.identify(_A, _identity(_HUB, name="lux-mcp"))
    registry.identify(_B, _identity(_HUB_B, name="lux-mcp"))

    assert (registry.hub_generation(_HUB), registry.hub_generation(_HUB_B)) == (_A, _B)


def test_generation_for_token_finds_the_declaring_hub() -> None:
    registry = ClientRegistry()
    registry.identify(_A, _identity())

    assert registry.generation_for_token(_HUB.wire_token) == _A


def test_generation_for_token_ignores_an_unidentified_client() -> None:
    registry = ClientRegistry()
    registry.admit(_A, object())  # type: ignore[arg-type]  # test double

    assert registry.generation_for_token(_HUB.wire_token) is None


def test_generation_for_an_absent_token_is_none() -> None:
    assert ClientRegistry().generation_for_token("nobody\x1f1") is None


def test_generation_for_token_excludes_a_test_probe() -> None:
    registry = ClientRegistry()
    registry.identify(_A, _identity(kind="test"))

    assert registry.generation_for_token(_HUB.wire_token) is None


def test_generation_for_token_distinguishes_two_live_hubs() -> None:
    registry = ClientRegistry()
    registry.identify(_A, _identity(_HUB))
    registry.identify(_B, _identity(_HUB_B))

    assert (
        registry.generation_for_token(_HUB.wire_token),
        registry.generation_for_token(_HUB_B.wire_token),
    ) == (_A, _B)


def test_live_hubs_lists_hubs_and_not_probes() -> None:
    registry = ClientRegistry()
    registry.identify(_A, _identity(_HUB))
    registry.identify(_B, _identity(_HUB_B, kind="test"))

    assert registry.live_hubs() == {_HUB}


def test_forget_drops_the_socket_and_identity_and_returns_the_identity() -> None:
    registry = ClientRegistry()
    registry.admit(_A, object())  # type: ignore[arg-type]  # test double
    registry.identify(_A, _identity())

    forgotten = registry.forget(_A)

    assert (forgotten, registry.identity_of(_A), registry.live_hubs()) == (
        _identity(),
        None,
        frozenset(),
    )


def test_a_forgotten_generation_is_never_matched_by_a_later_client() -> None:
    """A generation is never reused, so a later client cannot inherit an identity."""
    registry = ClientRegistry()
    registry.identify(_A, _identity())
    registry.forget(_A)

    assert registry.identity_of(ClientGeneration(_A.value + 1)) is None


def test_report_lists_each_client_with_its_name_and_how_long_it_has_been_here() -> None:
    registry = ClientRegistry()
    registry.identify(_A, _identity(name="lux-mcp", connect_time=100.0))

    assert registry.report(lambda: 112.34) == {
        "clients": [
            {"connection_id": _A.value, "name": "lux-mcp", "connected_seconds": 12.3}
        ]
    }


def test_report_of_no_clients_is_an_empty_list() -> None:
    assert ClientRegistry().report(lambda: 0.0) == {"clients": []}
