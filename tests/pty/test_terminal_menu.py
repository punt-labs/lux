"""Launcher callbacks register fresh and publish metadata, never unsolicited PTYs."""

from __future__ import annotations

import asyncio
import logging
from typing import cast
from unittest.mock import AsyncMock, Mock, call, patch

import pytest

from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.pty.current_shell import CurrentShell
from punt_lux.pty.lifetime import DaemonLifetime
from punt_lux.pty.menu_clients import TerminalClients
from punt_lux.pty.menu_listener import TerminalMenu
from punt_lux.pty.menu_process import MenuProcess
from punt_lux.pty.menu_projection import TerminalProjection
from punt_lux.wire.operations import OpError, SceneShown
from tests.pty.fake_daemon import FakeDaemon


class MenuDoubles:
    @staticmethod
    def daemon(*sessions: str) -> FakeDaemon:
        """Replace the daemon: each new request starts the next listed session."""
        return FakeDaemon(*sessions)

    @staticmethod
    def projection(factory: TerminalClients, *sessions: str) -> TerminalProjection:
        return MenuDoubles.projection_and_daemon(factory, *sessions)[0]

    @staticmethod
    def projection_and_daemon(
        factory: TerminalClients, *sessions: str
    ) -> tuple[TerminalProjection, FakeDaemon]:
        daemon = MenuDoubles.daemon(*sessions)
        with patch(
            "punt_lux.pty.current_shell.DaemonExchange.local", return_value=daemon
        ):
            return TerminalProjection(factory), daemon

    @staticmethod
    def clients() -> tuple[TerminalClients, Mock]:
        client = Mock()
        client.callback.register = AsyncMock(return_value=Mock())
        client.service.register = AsyncMock(return_value=Mock())
        client.scene.show = AsyncMock(return_value=SceneShown(scene_id="terminal"))
        factory = Mock(spec=TerminalClients)
        factory.client.return_value = client
        return cast("TerminalClients", factory), client


def test_registration_without_click_does_not_publish_a_shell_scene() -> None:
    factory, client = MenuDoubles.clients()
    projection = MenuDoubles.projection(factory)
    asyncio.run(projection.connected())
    client.callback.register.assert_awaited_once_with(
        "terminal", "Terminal", frame_id="terminal"
    )
    client.scene.show.assert_not_awaited()


def test_connecting_registers_the_terminal_service_fresh_each_time() -> None:
    factory, client = MenuDoubles.clients()
    projection = MenuDoubles.projection(factory)
    asyncio.run(projection.connected())
    asyncio.run(projection.connected())
    assert client.service.register.await_args_list == [
        call("terminal"),
        call("terminal"),
    ]


def test_a_refused_service_registration_is_an_error_and_does_not_stop_the_menu(
    caplog: pytest.LogCaptureFixture,
) -> None:
    factory, client = MenuDoubles.clients()
    client.service.register = AsyncMock(
        return_value=OpError(code="rejected", reason="another connection serves it")
    )
    projection = MenuDoubles.projection(factory)
    with caplog.at_level(logging.ERROR, logger="punt_lux.pty.menu_projection"):
        asyncio.run(projection.connected())
    assert "another connection serves it" in caplog.text
    assert "relayed terminal requests will not reach this daemon" in caplog.text
    client.callback.register.assert_awaited_once()


def test_registration_carries_the_frame_id_so_a_closed_frame_reopens() -> None:
    """The Clients-menu entry must register with the frame id.

    Without it a click after the user closes the terminal frame is routed here as
    a scene.show that no-ops against the still-installed scene, so the frame
    never reopens.
    """
    factory, client = MenuDoubles.clients()
    projection = MenuDoubles.projection(factory)
    asyncio.run(projection.connected())
    _args, kwargs = client.callback.register.await_args
    assert kwargs.get("frame_id") == "terminal"


def test_click_starts_one_session_and_reconnect_reuses_it() -> None:
    factory, client = MenuDoubles.clients()
    projection = MenuDoubles.projection(factory, "t0.7")
    asyncio.run(projection.clicked("unknown"))
    client.scene.show.assert_not_awaited()
    asyncio.run(projection.clicked("terminal"))
    asyncio.run(projection.connected())
    requests = [call.args[0] for call in client.scene.show.await_args_list]
    assert len(requests) == 2
    assert requests[0].scene_id == requests[1].scene_id == "terminal"
    assert requests[0].elements == requests[1].elements
    assert requests[0].elements[0]["session"] == "t0.7"
    assert "command" not in requests[0].elements[0]


def test_rejected_click_is_not_republished_on_reconnect() -> None:
    factory, client = MenuDoubles.clients()
    client.scene.show.return_value = OpError(code="rejected", reason="no")
    projection = MenuDoubles.projection(factory)
    asyncio.run(projection.clicked("terminal"))
    asyncio.run(projection.connected())
    assert client.scene.show.await_count == 1


def test_a_click_while_the_shell_runs_shows_it_again_and_starts_nothing() -> None:
    factory, client = MenuDoubles.clients()
    projection, daemon = MenuDoubles.projection_and_daemon(factory, "t0.1", "t0.2")
    asyncio.run(projection.clicked("terminal"))
    asyncio.run(projection.clicked("terminal"))
    sessions = [
        c.args[0].elements[0]["session"] for c in client.scene.show.await_args_list
    ]
    assert sessions == ["t0.1", "t0.1"]
    assert daemon.started == ["t0.1"]


def test_a_click_after_the_shell_ended_starts_a_new_one() -> None:
    factory, client = MenuDoubles.clients()
    projection, daemon = MenuDoubles.projection_and_daemon(factory, "t0.1", "t0.2")
    daemon.running = False
    asyncio.run(projection.clicked("terminal"))
    asyncio.run(projection.clicked("terminal"))
    sessions = [
        c.args[0].elements[0]["session"] for c in client.scene.show.await_args_list
    ]
    assert sessions == ["t0.1", "t0.2"]


def test_a_refused_scene_ends_the_shell_it_just_started() -> None:
    factory, client = MenuDoubles.clients()
    client.scene.show.return_value = OpError(code="rejected", reason="no")
    projection, daemon = MenuDoubles.projection_and_daemon(factory, "t0.1")
    asyncio.run(projection.clicked("terminal"))
    assert daemon.killed == ["t0.1"]


def test_a_refused_start_leaves_the_menu_serving() -> None:
    factory, client = MenuDoubles.clients()
    daemon = MenuDoubles.daemon()
    with (
        patch("punt_lux.pty.menu_listener.TerminalClients", return_value=factory),
        patch(
            "punt_lux.pty.current_shell.DaemonExchange.local",
            return_value=daemon,
        ),
    ):
        menu = TerminalMenu()
    daemon.refuse("terminal session limit")
    asyncio.run(menu._clicked("terminal"))
    client.scene.show.assert_not_awaited()


@pytest.mark.parametrize(
    "error", [OSError("Hub absent"), HubUnavailableError("Hub absent")]
)
def test_listener_guard_does_not_drop_owner_on_projection_error(error: OSError) -> None:
    factory, client = MenuDoubles.clients()
    client.callback.register.side_effect = error
    client.scene.show.side_effect = error
    with (
        patch("punt_lux.pty.menu_listener.TerminalClients", return_value=factory),
        patch(
            "punt_lux.pty.current_shell.DaemonExchange.local",
            return_value=MenuDoubles.daemon(),
        ),
    ):
        menu = TerminalMenu()
    asyncio.run(menu._connected())
    asyncio.run(menu._clicked("terminal"))


@pytest.mark.parametrize("operation", ["connect", "click", "listen"])
def test_listener_does_not_swallow_programmer_errors(operation: str) -> None:
    factory, client = MenuDoubles.clients()
    with (
        patch("punt_lux.pty.menu_listener.TerminalClients", return_value=factory),
        patch(
            "punt_lux.pty.current_shell.DaemonExchange.local",
            return_value=MenuDoubles.daemon(),
        ),
    ):
        menu = TerminalMenu()
    error = ProgrammerError("broken invariant")
    client.callback.register.side_effect = error
    client.scene.show.side_effect = error
    with pytest.raises(ProgrammerError, match="broken invariant"):
        if operation == "connect":
            asyncio.run(menu._connected())
        elif operation == "click":
            asyncio.run(menu._clicked("terminal"))
        else:
            listener = Mock()
            listener.listen = AsyncMock(side_effect=error)
            with patch.object(factory, "listener", return_value=listener):
                asyncio.run(menu.serve())


def test_menu_lifetime_does_not_idle_out_when_empty() -> None:
    lifetime = DaemonLifetime(None)
    assert not lifetime.expired(0, 0)
    assert not lifetime.expired(0, 0)


def test_unstarted_menu_process_close_is_safe() -> None:
    process = MenuProcess()
    process.close()
    process.close()


def test_a_failed_release_keeps_the_shell_so_it_can_be_retried() -> None:
    daemon = FakeDaemon("t0.1")
    with patch("punt_lux.pty.current_shell.DaemonExchange.local", return_value=daemon):
        current = CurrentShell.local()
    current.obtain()
    daemon.refuse_kill("close failed", retryable=True)
    current.release()
    assert current.session == "t0.1"
    daemon.allow_kill()
    current.release()
    assert (current.session, daemon.killed) == ("", ["t0.1"])


def test_releasing_a_shell_the_daemon_no_longer_holds_logs_no_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    daemon = FakeDaemon("t0.1")
    with patch("punt_lux.pty.current_shell.DaemonExchange.local", return_value=daemon):
        current = CurrentShell.local()
    current.obtain()
    daemon.refuse_kill("unknown terminal session t0.1")
    current.release()
    assert current.session == ""
    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []


def test_a_shell_that_ended_while_the_hub_was_down_is_not_shown_again() -> None:
    factory, client = MenuDoubles.clients()
    projection, daemon = MenuDoubles.projection_and_daemon(factory, "t0.1")
    asyncio.run(projection.clicked("terminal"))
    daemon.running = False
    asyncio.run(projection.connected())
    assert client.scene.show.await_count == 1


def test_a_refused_reshow_does_not_kill_the_shell_the_user_is_using() -> None:
    factory, client = MenuDoubles.clients()
    projection, daemon = MenuDoubles.projection_and_daemon(factory, "t0.1")
    asyncio.run(projection.clicked("terminal"))
    client.scene.show.return_value = OpError(code="rejected", reason="no")
    asyncio.run(projection.connected())
    asyncio.run(projection.clicked("terminal"))
    assert daemon.killed == []


def test_the_listener_hands_the_hub_the_request_handler() -> None:
    """Relayed requests reach the helper only if its listener was given a handler."""
    client = Mock()
    clients = TerminalClients()
    handler = Mock()
    with patch("punt_lux.pty.menu_clients.LuxClient.for_identity", return_value=client):
        clients.listener(Mock(), Mock(), handler)
    assert client.listener.call_args.kwargs["on_request"] is handler
