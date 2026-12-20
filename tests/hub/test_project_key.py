"""ProjectKey: the Projects submenu a session's commands appear under (DES-103).

Sessions declaring one repository path on one host share a key, so they share a
submenu. The path, not the directory name, is the key, and the host is part of
it. A session with no repository keeps the submenu its roster name gives it.
"""

from __future__ import annotations

from punt_lux.hub.project_key import ProjectKey
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.applet_name_format import format_name
from punt_lux.wire.model.client_identity import ClientIdentity


def _mcp(repo: str | None, host: str = "keble") -> ClientIdentity:
    return ClientIdentity(kind="mcp-session", name="claude", repo=repo, host=host)


def _key(cid: str, identity: ClientIdentity) -> ProjectKey:
    return ProjectKey.of(ConnectionId(cid), identity)


def test_two_sessions_in_one_checkout_share_a_key() -> None:
    assert _key("a", _mcp("/w/lux")) == _key("b", _mcp("/w/lux"))


def test_two_checkouts_with_one_directory_name_do_not_share() -> None:
    assert _key("a", _mcp("/work/lux")) != _key("b", _mcp("/forks/lux"))


def test_one_path_on_two_machines_does_not_share() -> None:
    assert _key("a", _mcp("/w/lux", "mac")) != _key("b", _mcp("/w/lux", "pembroke"))


def test_applets_of_different_sessions_in_one_checkout_share() -> None:
    first = ClientIdentity(
        kind="applet", name=format_name("lux", 111, "lux-notes"), repo="/w/lux"
    )
    second = ClientIdentity(
        kind="applet", name=format_name("lux", 222, "lux-notes"), repo="/w/lux"
    )

    assert _key("a", first) == _key("b", second)


def test_two_sessions_at_the_root_share_a_key() -> None:
    assert _key("a", _mcp("/")) == _key("b", _mcp("//"))


def test_a_daemon_is_its_own_key() -> None:
    voxd = ClientIdentity(kind="app", name="voxd")

    assert _key("a", voxd) != _key("b", voxd)
