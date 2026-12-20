"""CallbackMenuReplica: a reader that snapshotted earlier is numbered earlier."""

from __future__ import annotations

import threading
from typing import final

from punt_lux.hub.callback_menu import CallbackMenuReplica
from punt_lux.hub.client_roster import ClientRoster
from punt_lux.hub.client_session import ClientSession
from punt_lux.hub.named_sessions import NamedSessions
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.menu_models import Menu, MenuAction
from punt_lux.wire.model.session_callback import SessionCallback


@final
class _SilentLeg:
    def wake(self) -> None:
        """Nothing to push."""


def _session(repo: str) -> ClientSession:
    return (
        ClientSession(0.0)
        .with_identity(
            ClientIdentity(kind="mcp-session", name="claude", repo=repo, host="mac")
        )
        .attached(_SilentLeg())
        .with_callback(SessionCallback(id="b", label="Notes"))
    )


@final
class _Registry:
    """Hands out a stale snapshot first, holding it until released."""

    def __init__(self) -> None:
        a, b = ConnectionId("a"), ConnectionId("b")
        roster = ClientRoster()
        self._stale = NamedSessions.over(
            {a: _session("/w/lux"), b: _session("/f/lux")}, roster
        )
        self._fresh = NamedSessions.over({b: _session("/f/lux")}, roster)
        self.captured = threading.Event()
        self.release = threading.Event()
        self._calls = 0
        self._guard = threading.Lock()

    def named_sessions(self) -> NamedSessions:
        with self._guard:
            self._calls += 1
            first = self._calls == 1
        if not first:
            return self._fresh
        snapshot = self._stale
        self.captured.set()
        self.release.wait(5)
        return snapshot


def _titles(menus: list[Menu]) -> dict[str, str]:
    """Return each submenu's title by the connection its command belongs to."""
    (projects,) = menus
    return {
        item.id.split("\x1f")[1]: submenu.label
        for submenu in projects.items
        if isinstance(submenu, Menu)
        for item in submenu.items
        if isinstance(item, MenuAction)
    }


def test_a_stale_snapshot_read_first_is_numbered_before_a_fresh_one() -> None:
    registry = _Registry()
    replica = CallbackMenuReplica(registry)  # type: ignore[arg-type]
    results: dict[str, dict[str, str]] = {}

    def read(name: str) -> None:
        results[name] = _titles(replica.callback_menus())

    stale = threading.Thread(target=read, args=("stale",))
    stale.start()
    assert registry.captured.wait(5)
    fresh = threading.Thread(target=read, args=("fresh",))
    fresh.start()
    fresh.join(0.3)
    registry.release.set()
    stale.join(5)
    fresh.join(5)

    assert results == {
        "stale": {"a": "lux", "b": "lux (2)"},
        "fresh": {"b": "lux (2)"},
    }
