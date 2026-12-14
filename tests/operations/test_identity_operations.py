"""IdentityOperations — the identify first-call and the introspection it feeds.

Identifying records a validated ClientIdentity against the caller's connection;
a malformed declaration is an ``invalid_request`` naming the field and records
nothing. Sharing one ``HubDisplay`` with a read, an identified session's
``list_clients`` entry carries the record while an unidentified one shows the
connection-only shape. The ``identification_required`` challenge is the shape
PR-2 wires onto the operations that demand identity.
"""

from __future__ import annotations

from collections.abc import Mapping

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.client_listing import ClientListing
from punt_lux.operations.display_reply import DisplayReply
from punt_lux.operations.identity import IdentityOperations
from punt_lux.operations.queries import QueryOperations
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.identity import Identified


class _ForbiddenPort:
    """A DisplayPort that fails the test if a proxied call is made."""

    def query(self, method: str, params: Mapping[str, object]) -> DisplayReply:
        msg = f"read reached around to the display: query({method!r})"
        raise AssertionError(msg)

    def ping(self, wait: float | None) -> DisplayReply:
        msg = f"read reached around to the display: ping({wait!r})"
        raise AssertionError(msg)

    @property
    def is_connected(self) -> bool:
        return True


def _scope(connection: str) -> Scope:
    return Scope.in_process(ConnectionId(connection))


def _zero_inbox_depth(_connection_id: ConnectionId) -> int:
    """Report every connection's inbox empty; this test doesn't exercise it."""
    return 0


def test_identify_records_the_identity_and_echoes_it() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    clients = factory.clients
    ops = IdentityOperations(lifecycle, clients)

    result = ops.identify(
        {"kind": "mcp-session", "name": "claude", "repo": "/w/lux", "agent": "claude"},
        scope=_scope("c1"),
    )

    assert isinstance(result, Identified)
    assert result.identity.name == "claude"
    assert result.identity.repo == "/w/lux"
    session = clients.live_sessions()[ConnectionId("c1")]
    assert session.identity == result.identity


def test_identify_a_headless_cli_without_a_repo() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    clients = factory.clients
    result = IdentityOperations(lifecycle, clients).identify(
        {"kind": "cli", "name": "lux-cli"}, scope=_scope("c1")
    )
    assert isinstance(result, Identified)
    assert result.identity.repo is None


def test_validate_returns_the_identity_and_records_nothing() -> None:
    # A capture-only writer needs a well-formed identity but no session: the
    # validate-only half of identify leaves the registry untouched.
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    clients = factory.clients
    ops = IdentityOperations(factory.lifecycle, clients)

    result = ops.validate({"kind": "app", "name": "snapshot-check"})

    assert isinstance(result, ClientIdentity)
    assert result.name == "snapshot-check"
    assert clients.live_sessions() == {}


def test_validate_rejects_a_malformed_declaration_by_field() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    result = IdentityOperations(factory.lifecycle, factory.clients).validate(
        {"kind": "daemon", "name": "x"}
    )
    assert isinstance(result, OpError)
    assert result.code == "invalid_request"
    assert "kind" in result.reason


def test_bad_kind_is_invalid_request_and_records_nothing() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    clients = factory.clients
    result = IdentityOperations(lifecycle, clients).identify(
        {"kind": "daemon", "name": "x"}, scope=_scope("c1")
    )
    assert isinstance(result, OpError)
    assert result.code == "invalid_request"
    assert "kind" in result.reason
    # A rejected declaration binds nothing — the connection stays unregistered.
    assert clients.live_sessions() == {}


def test_missing_name_is_invalid_request() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    clients = factory.clients
    result = IdentityOperations(lifecycle, clients).identify(
        {"kind": "cli"}, scope=_scope("c1")
    )
    assert isinstance(result, OpError)
    assert result.code == "invalid_request"
    assert "name" in result.reason


def test_relative_repo_is_invalid_request() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    lifecycle = factory.lifecycle
    clients = factory.clients
    result = IdentityOperations(lifecycle, clients).identify(
        {"kind": "cli", "name": "lux", "repo": "relative/path"}, scope=_scope("c1")
    )
    assert isinstance(result, OpError)
    assert result.code == "invalid_request"
    assert "repo" in result.reason


def test_list_clients_shows_the_record_only_for_identified_sessions() -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    lifecycle = factory.lifecycle
    clients = factory.clients
    IdentityOperations(lifecycle, clients).identify(
        {"kind": "cli", "name": "lux", "repo": "/w/lux"}, scope=_scope("identified")
    )
    lifecycle.arrive(ConnectionId("anonymous"), UNOBSERVED)
    reader = QueryOperations(
        store,
        _ForbiddenPort(),
        ClientListing(store, clients, Hub(), _zero_inbox_depth),
    )

    by_id = {c.connection_id: c for c in reader.list_clients().clients}

    assert by_id["identified"].identity is not None
    assert by_id["identified"].identity.repo == "/w/lux"
    # An unidentified session is a real connection with no declared identity.
    assert by_id["anonymous"].identity is None


def test_identification_required_challenge_constructs_with_its_code() -> None:
    err = OpError.identification_required("identify before installing UI")
    assert err.kind == "error"
    assert err.code == "identification_required"
    assert err.reason == "identify before installing UI"
