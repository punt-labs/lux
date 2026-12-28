"""The Hub-owned menu routes over the real facade through TestClient."""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path
from typing import TYPE_CHECKING, cast
from unittest.mock import Mock

import pytest

from punt_lux.client._rest_transport import _RestTransport
from punt_lux.client.facade import LuxClient
from punt_lux.pty.daemon_exchange import DaemonExchange, SessionRefusedError
from punt_lux.pty.launcher_menu import LauncherMenu
from punt_lux.pty.menu_clients import TerminalClients
from tests.client.test_rest_transport import SurfaceTransport
from tests.pty.fake_daemon import FakeDaemon

from ._fakes import DEFAULT_IDENTITY_MODEL, make_client

if TYPE_CHECKING:
    from fastapi.testclient import TestClient


def test_list_menus_is_empty_initially() -> None:
    client = make_client()
    resp = client.get("/menus")
    assert resp.status_code == 200
    assert resp.json() == {"kind": "ok", "menus": []}


def test_set_menu_then_list_reflects_it() -> None:
    client = make_client()
    body = {
        "menus": [
            {
                "label": "Tools",
                "items": [{"kind": "action", "id": "run", "label": "Run"}],
            }
        ]
    }
    assert client.put("/menus", json=body).status_code == 200
    listed = client.get("/menus").json()
    assert [m["label"] for m in listed["menus"]] == ["Tools"]


def test_set_menu_rejects_a_malformed_entry_with_422() -> None:
    # An id-less, non-separator action is not a real state; the discriminated
    # MenuEntry rejects it at bind time.
    client = make_client()
    body = {
        "menus": [{"label": "Tools", "items": [{"kind": "action", "label": "Run"}]}]
    }
    assert client.put("/menus", json=body).status_code == 422


def test_register_callback_succeeds_for_an_identified_listening_caller() -> None:
    client = make_client(listening=True)  # identity headers plus a live listen leg
    resp = client.post(
        "/menus/callbacks", json={"callback": {"id": "notes", "label": "Notes"}}
    )
    assert resp.status_code == 200
    assert resp.json() == {"kind": "ok"}


def test_non_terminal_client_cannot_register_a_project_launcher() -> None:
    client = make_client(listening=True)
    resp = client.post(
        "/menus/callbacks",
        json={
            "callback": {"id": "launcher:Git", "label": "Git", "project": "/work/biff"}
        },
    )
    assert resp.status_code == 422
    assert "terminal" in resp.json()["detail"]
    assert "Git" not in client.get("/menus").text


def test_register_callback_then_list_shows_the_client_under_clients() -> None:
    client = make_client(listening=True)
    client.post(
        "/menus/callbacks", json={"callback": {"id": "notes", "label": "Notes"}}
    )
    listed = client.get("/menus").json()
    # One Clients menu, with the caller under it named for its repository.
    assert [m["label"] for m in listed["menus"]] == ["Projects"]
    assert [m["label"] for m in listed["menus"][0]["items"]] == ["lux"]


def test_register_callback_without_a_listen_leg_is_refused_with_403() -> None:
    # A one-shot REST caller can never be told its menu item was clicked, so it may
    # not own one. 403, not 401: the caller is perfectly well named, and no header
    # it could add would make its connection deliverable.
    client = make_client()  # identified, but holding no listen leg
    resp = client.post(
        "/menus/callbacks", json={"callback": {"id": "notes", "label": "Notes"}}
    )
    assert resp.status_code == 403
    assert "listen leg" in resp.json()["detail"]


def test_register_callback_without_identity_is_challenged() -> None:
    # On REST the owning scope is resolved from the headers as a dependency, so an
    # unidentified request is challenged before any operation — and therefore
    # before the push gate — whether or not a leg is held.
    client = make_client(identity={}, listening=True)
    resp = client.post(
        "/menus/callbacks", json={"callback": {"id": "notes", "label": "Notes"}}
    )
    assert resp.status_code == 401


def test_register_callback_rejects_an_empty_id_with_422() -> None:
    client = make_client(listening=True)
    resp = client.post(
        "/menus/callbacks", json={"callback": {"id": "", "label": "Notes"}}
    )
    assert resp.status_code == 422


def _command_labels(surface: TestClient) -> list[str]:
    """Return the labels of the one project's commands, in the Hub's order."""
    listed = surface.get("/menus").json()
    project = listed["menus"][0]["items"][0]
    return [item["label"] for item in project["items"] if item.get("label")]


def test_a_leading_callback_from_the_library_is_listed_first() -> None:
    surface = make_client(listening=True)
    rest = _RestTransport(SurfaceTransport(surface), DEFAULT_IDENTITY_MODEL)
    rest.register_callback("aider", "Aider")
    rest.register_callback("terminal", "New terminal", leading=True)
    assert _command_labels(surface)[:2] == ["New terminal", "Aider"]


def test_the_terminal_menu_lists_new_terminal_above_an_earlier_name() -> None:
    surface = make_client(listening=True)
    rest = _RestTransport(SurfaceTransport(surface), DEFAULT_IDENTITY_MODEL)
    clients = Mock(spec=TerminalClients)
    clients.client.return_value = LuxClient(rest, DEFAULT_IDENTITY_MODEL)
    daemon = FakeDaemon()
    daemon.launchers = ("Aider",)
    menu = LauncherMenu(
        cast("TerminalClients", clients), cast("DaemonExchange", daemon)
    )
    asyncio.run(menu.publish())
    assert _command_labels(surface)[:2] == ["New terminal", "Aider"]


def test_a_launcher_that_left_the_list_leaves_the_menu() -> None:
    surface = make_client(listening=True)
    rest = _RestTransport(SurfaceTransport(surface), DEFAULT_IDENTITY_MODEL)
    clients = Mock(spec=TerminalClients)
    clients.client.return_value = LuxClient(rest, DEFAULT_IDENTITY_MODEL)
    daemon = FakeDaemon()
    daemon.launchers = ("htop", "team/logs", "lazygit")
    menu = LauncherMenu(
        cast("TerminalClients", clients), cast("DaemonExchange", daemon)
    )
    asyncio.run(menu.publish())
    daemon.launchers = ("htop", "git ui")  # one renamed, one deleted
    asyncio.run(menu.publish())
    assert sorted(_command_labels(surface)) == ["New terminal", "git ui", "htop"]


def test_problems_in_the_file_show_in_the_menu_and_open_a_frame() -> None:
    surface = make_client(listening=True)
    rest = _RestTransport(SurfaceTransport(surface), DEFAULT_IDENTITY_MODEL)
    clients = Mock(spec=TerminalClients)
    clients.client.return_value = LuxClient(rest, DEFAULT_IDENTITY_MODEL)
    daemon = FakeDaemon()
    daemon.launchers = ("htop",)
    daemon.problems = ('launcher 2 "logs": unknown key "comand"', "launcher 3: x")
    menu = LauncherMenu(
        cast("TerminalClients", clients), cast("DaemonExchange", daemon)
    )

    async def publish_and_click() -> None:
        await menu.publish()
        await menu.clicked("terminals-problems")

    asyncio.run(publish_and_click())
    assert "terminals.toml: 2 problems" in _command_labels(surface)
    assert "comand" in surface.get("/scenes/terminals-problems").text

    daemon.problems = ()
    asyncio.run(menu.publish())
    assert sorted(_command_labels(surface)) == ["New terminal", "htop"]
    assert "No problems" in surface.get("/scenes/terminals-problems").text


def test_a_problems_frame_the_user_closed_stays_closed() -> None:
    surface = make_client(listening=True)
    rest = _RestTransport(SurfaceTransport(surface), DEFAULT_IDENTITY_MODEL)
    clients = Mock(spec=TerminalClients)
    client = LuxClient(rest, DEFAULT_IDENTITY_MODEL)
    clients.client.return_value = client
    daemon = FakeDaemon()
    daemon.problems = ("launcher 1: x",)
    menu = LauncherMenu(
        cast("TerminalClients", clients), cast("DaemonExchange", daemon)
    )

    async def close_then_edit() -> None:
        await menu.publish()
        await menu.clicked("terminals-problems")
        await client.scene.clear("terminals-problems")
        daemon.problems = ("launcher 1: x", "launcher 2: y")
        await menu.publish()

    asyncio.run(close_then_edit())
    assert surface.get("/scenes").json()["scenes"] == []


def test_a_refused_click_shows_why_in_a_frame() -> None:
    surface = make_client(listening=True)
    rest = _RestTransport(SurfaceTransport(surface), DEFAULT_IDENTITY_MODEL)
    clients = Mock(spec=TerminalClients)
    clients.client.return_value = LuxClient(rest, DEFAULT_IDENTITY_MODEL)
    daemon = FakeDaemon()
    daemon.refuse("unknown launcher 'htop'", code="not_found")
    menu = LauncherMenu(
        cast("TerminalClients", clients), cast("DaemonExchange", daemon)
    )

    with pytest.raises(SessionRefusedError):
        asyncio.run(menu.clicked("launcher:htop"))

    shown = surface.get("/scenes/terminals-refused").text
    assert "htop is no longer in terminals.toml." in shown
    assert daemon.started == []


def _click_that_fails(daemon: object, failure: type[Exception]) -> str:
    """Click ``htop`` against ``daemon`` and return the frame the Hub then holds."""
    surface = make_client(listening=True)
    rest = _RestTransport(SurfaceTransport(surface), DEFAULT_IDENTITY_MODEL)
    clients = Mock(spec=TerminalClients)
    clients.client.return_value = LuxClient(rest, DEFAULT_IDENTITY_MODEL)
    menu = LauncherMenu(
        cast("TerminalClients", clients), cast("DaemonExchange", daemon)
    )
    with pytest.raises(failure):
        asyncio.run(menu.clicked("launcher:htop"))
    # The title is in the list of frames; the lines are in the scene.
    detail = surface.get("/scenes/terminals-refused").text
    return surface.get("/scenes").text + detail


def test_a_click_with_no_daemon_says_the_terminal_did_not_start(
    tmp_path: Path,
) -> None:
    shown = _click_that_fails(DaemonExchange(tmp_path / "none.sock"), OSError)

    assert "Terminal not started" in shown
    assert "htop did not start: the terminal service cannot be reached." in shown
    assert "Errno" not in shown


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (TimeoutError("luxd-pty did not answer"), "did not answer in time"),
        (ConnectionError("luxd-pty closed the connection"), "closed the connection"),
    ],
    ids=["timeout", "hang-up"],
)
def test_a_click_the_daemon_may_have_taken_says_so(error: OSError, reason: str) -> None:
    daemon = FakeDaemon()
    daemon.go_away(error)

    shown = _click_that_fails(daemon, OSError)

    assert "Terminal may not have started" in shown
    assert f"htop may not have started: the terminal service {reason}." in shown


def test_a_problems_click_with_no_daemon_says_they_could_not_be_read(
    tmp_path: Path,
) -> None:
    surface = make_client(listening=True)
    rest = _RestTransport(SurfaceTransport(surface), DEFAULT_IDENTITY_MODEL)
    clients = Mock(spec=TerminalClients)
    clients.client.return_value = LuxClient(rest, DEFAULT_IDENTITY_MODEL)
    menu = LauncherMenu(
        cast("TerminalClients", clients), DaemonExchange(tmp_path / "none.sock")
    )

    with pytest.raises(OSError, match="unreachable"):
        asyncio.run(menu.clicked("terminals-problems"))

    shown = surface.get("/scenes/terminals-problems").text
    assert "The problems could not be read: the terminal service cannot be" in shown


def _frame_of(surface: TestClient, scene: str) -> str:
    """Return the frame the Hub holds ``scene`` in."""
    (found,) = [
        entry
        for entry in surface.get("/scenes").json()["scenes"]
        if entry["local_id"] == scene
    ]
    return str(found["frame_id"])


@pytest.mark.parametrize(
    ("click", "scene"),
    [
        ("launcher:htop", "terminals-refused"),
        ("terminals-problems", "terminals-problems"),
    ],
    ids=["refused", "problems"],
)
def test_each_click_answers_in_a_new_frame_a_refresh_does_not(
    click: str, scene: str
) -> None:
    """A frame the user docked stays docked; only a new one comes on screen."""
    surface = make_client(listening=True)
    rest = _RestTransport(SurfaceTransport(surface), DEFAULT_IDENTITY_MODEL)
    clients = Mock(spec=TerminalClients)
    clients.client.return_value = LuxClient(rest, DEFAULT_IDENTITY_MODEL)
    daemon = FakeDaemon()
    daemon.problems = ("launcher 1: x",)
    menu = LauncherMenu(
        cast("TerminalClients", clients), cast("DaemonExchange", daemon)
    )

    async def click_once() -> str:
        daemon.refuse("unknown launcher 'htop'" if scene.endswith("refused") else "")
        with contextlib.suppress(SessionRefusedError):
            await menu.clicked(click)
        return _frame_of(surface, scene)

    async def twice_then_refresh() -> tuple[str, str, str]:
        first, second = await click_once(), await click_once()
        daemon.refuse("")
        daemon.problems = ("launcher 1: x", "launcher 2: y")
        await menu.publish()
        return first, second, _frame_of(surface, scene)

    first, second, refreshed = asyncio.run(twice_then_refresh())

    assert first != second
    assert refreshed == second
    assert len(surface.get("/scenes").json()["scenes"]) == 1


def test_a_restarted_helper_redraws_the_open_problems_frame_where_it_is() -> None:
    surface = make_client(listening=True)

    def helper(daemon: FakeDaemon) -> LauncherMenu:
        rest = _RestTransport(SurfaceTransport(surface), DEFAULT_IDENTITY_MODEL)
        clients = Mock(spec=TerminalClients)
        clients.client.return_value = LuxClient(rest, DEFAULT_IDENTITY_MODEL)
        return LauncherMenu(
            cast("TerminalClients", clients), cast("DaemonExchange", daemon)
        )

    daemon = FakeDaemon()
    daemon.problems = ('launcher 1: unknown key "comand"',)

    async def old_helper() -> None:
        menu = helper(daemon)
        await menu.publish()
        await menu.clicked("terminals-problems")

    asyncio.run(old_helper())
    before = _frame_of(surface, "terminals-problems")
    daemon.problems = ()
    asyncio.run(helper(daemon).publish())  # a restarted service, a fixed file

    assert "No problems" in surface.get("/scenes/terminals-problems").text
    assert _frame_of(surface, "terminals-problems") == before


def test_a_new_helper_opens_no_problems_frame_of_its_own() -> None:
    surface = make_client(listening=True)
    rest = _RestTransport(SurfaceTransport(surface), DEFAULT_IDENTITY_MODEL)
    clients = Mock(spec=TerminalClients)
    clients.client.return_value = LuxClient(rest, DEFAULT_IDENTITY_MODEL)
    daemon = FakeDaemon()
    daemon.problems = ("launcher 1: x",)
    menu = LauncherMenu(
        cast("TerminalClients", clients), cast("DaemonExchange", daemon)
    )

    asyncio.run(menu.publish())

    assert surface.get("/scenes").json()["scenes"] == []


@pytest.mark.parametrize(
    ("name", "label"),
    [
        ("top", "top (added)"),
        ("n" * 56, "n" * 56 + " (added)"),
        ("n" * 57, "n" * 55 + "\u2026 (added)"),
        ("n" * 59, "n" * 55 + "\u2026 (added)"),
    ],
    ids=["short", "just-fits", "just-over", "longest"],
)
def test_an_added_launchers_entry_says_it_was_added(name: str, label: str) -> None:
    surface = make_client(listening=True)
    rest = _RestTransport(SurfaceTransport(surface), DEFAULT_IDENTITY_MODEL)
    clients = Mock(spec=TerminalClients)
    clients.client.return_value = LuxClient(rest, DEFAULT_IDENTITY_MODEL)
    daemon = FakeDaemon()
    daemon.launchers, daemon.added = ("htop", name), 1
    menu = LauncherMenu(
        cast("TerminalClients", clients), cast("DaemonExchange", daemon)
    )

    asyncio.run(menu.publish())

    assert _command_labels(surface) == ["New terminal", "htop", label]
