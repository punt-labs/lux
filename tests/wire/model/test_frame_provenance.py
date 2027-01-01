"""Public origin records never expose repository paths or connection IDs."""

from __future__ import annotations

from punt_lux.kernel.client_host import ClientHost
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.local_host import LocalHost
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.frame_provenance import FrameProvenance
from punt_lux.wire.model.messages.scene import SceneMessage
from punt_lux.wire.model.scope import Scope


def test_no_project_or_connection_leaks() -> None:
    identity = ClientIdentity(kind="cli", host="worker", name="daily")
    source = FrameProvenance.published_by(identity, passive=True)
    assert source.model_dump() == {"host": "worker", "client": "daily", "passive": True}
    assert FrameProvenance.model_validate_json(source.model_dump_json()) == source


def test_terminal_socket_path_stays_private() -> None:
    identity = ClientIdentity.terminal_daemon(30, socket="/private/home/pty.sock")
    source = FrameProvenance.published_by(identity, passive=False)
    assert source.client == "luxd-pty"
    assert "/private" not in source.model_dump_json()


def test_explicit_null_is_an_unattributed_scene() -> None:
    wire = SceneMessage(id="scene", frame_id="frame", elements=[]).to_dict()
    assert (
        SceneMessage.from_dict(wire | {"frame_provenance": None}).frame_provenance
        is None
    )


def test_unnamed_session_keeps_the_observed_peer_only() -> None:
    scope = Scope.observed(ConnectionId("secret"), ClientHost.of("192.0.2.1"))
    assert FrameProvenance.unidentified(scope).model_dump() == {
        "host": "192.0.2.1",
        "client": "unidentified",
        "passive": False,
    }


def test_unobserved_session_uses_local_host_without_identifiers() -> None:
    scope = Scope.in_process(ConnectionId("secret"))
    assert FrameProvenance.unidentified(scope).model_dump() == {
        "host": LocalHost.name(),
        "client": "unidentified",
        "passive": False,
    }
