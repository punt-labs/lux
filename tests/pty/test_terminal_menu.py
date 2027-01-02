"""Each click starts a new shell; menu failures never drop the owner."""

from __future__ import annotations

import asyncio
import logging
from typing import cast
from unittest.mock import AsyncMock, Mock, call, patch

import pytest

from punt_lux.client.end_server import EndServer
from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.pty.daemon_exchange import DaemonExchange, SessionRefusedError
from punt_lux.pty.entry_runtime import TerminalRuntime
from punt_lux.pty.launcher_menu import LauncherMenu
from punt_lux.pty.lifetime import DaemonLifetime
from punt_lux.pty.menu_clients import TerminalClients
from punt_lux.pty.menu_entry import MenuEntryPoint
from punt_lux.pty.menu_listener import TerminalMenu
from punt_lux.pty.menu_process import MenuProcess
from punt_lux.wire.operations import OpError
from punt_lux.wire.stream.launcher_callback import LauncherCallback
from tests.pty.fake_daemon import FakeDaemon

REAL_SLEEP = asyncio.sleep  # a patched sleep replaces asyncio.sleep itself


async def _yield(_delay: float) -> None:
    """Stand in for a back-off sleep that still hands control to other tasks."""
    await REAL_SLEEP(0)


class MenuDoubles:
    @staticmethod
    def clients() -> tuple[TerminalClients, Mock]:
        client = Mock()
        client.callback.register = AsyncMock(return_value=Mock())
        client.service.register = AsyncMock(return_value=Mock())
        client.scene.show = AsyncMock(return_value=Mock())
        client.scene.ls = AsyncMock(return_value=Mock(scenes=[]))
        factory = Mock(spec=TerminalClients)
        factory.client.return_value = client
        return cast("TerminalClients", factory), client

    @staticmethod
    def menu(daemon: FakeDaemon) -> tuple[TerminalMenu, Mock]:
        factory, client = MenuDoubles.clients()
        return TerminalMenu(factory, cast("DaemonExchange", daemon)), client

    @staticmethod
    def entries(daemon: FakeDaemon) -> tuple[LauncherMenu, Mock]:
        factory, client = MenuDoubles.clients()
        return LauncherMenu(factory, cast("DaemonExchange", daemon)), client


def test_the_menu_lists_new_terminal_then_each_launcher() -> None:
    daemon = FakeDaemon()
    daemon.launchers = ("htop", "lazygit")
    entries, client = MenuDoubles.entries(daemon)
    asyncio.run(entries.publish())
    assert client.callback.register.await_args_list == [
        call("terminal", "New terminal", shortcut="Mod+Return", leading=True),
        call("launcher:" + LauncherCallback.key("htop", "", ""), "htop"),
        call("launcher:" + LauncherCallback.key("lazygit", "", ""), "lazygit"),
    ]
    assert daemon.started == []


def test_registration_carries_no_frame_id_so_every_click_runs() -> None:
    daemon = FakeDaemon()
    daemon.launchers = ("htop",)
    entries, client = MenuDoubles.entries(daemon)
    asyncio.run(entries.publish())
    for entry in client.callback.register.await_args_list:
        assert "frame_id" not in entry.kwargs
        assert len(entry.args) == 2


def test_new_terminal_is_listed_even_when_the_daemon_cannot_list() -> None:
    daemon = FakeDaemon()
    daemon.go_away(OSError("daemon gone"))
    entries, client = MenuDoubles.entries(daemon)
    with pytest.raises(OSError, match="daemon gone"):
        asyncio.run(entries.publish())
    client.callback.register.assert_awaited_once()


def test_a_refused_registration_is_retried_until_accepted() -> None:
    daemon = FakeDaemon()
    entries, client = MenuDoubles.entries(daemon)
    refusal = OpError(code="rejected", reason="not yet", retryable=True)
    client.callback.register = AsyncMock(side_effect=[refusal, refusal, Mock()])

    async def scenario() -> None:
        task = asyncio.create_task(entries.serve())
        entries.connected()
        async with asyncio.timeout(5):
            while client.callback.register.await_count < 3:
                await asyncio.sleep(0.01)
        task.cancel()

    with patch.object(LauncherMenu, "FIRST_DELAY_S", 0.01):
        asyncio.run(scenario())


def test_nothing_is_registered_without_a_hub_connection() -> None:
    entries, client = MenuDoubles.entries(FakeDaemon())

    async def scenario() -> None:
        task = asyncio.create_task(entries.serve())
        entries.refresh()
        await asyncio.sleep(0.05)
        entries.connected()
        entries.disconnected()
        await asyncio.sleep(0.05)
        task.cancel()

    asyncio.run(scenario())
    client.callback.register.assert_not_awaited()


def test_an_unknown_callback_starts_nothing() -> None:
    daemon = FakeDaemon()
    entries, _client = MenuDoubles.entries(daemon)
    asyncio.run(entries.clicked("unknown"))
    assert daemon.started == []


def test_each_click_starts_a_new_session() -> None:
    daemon = FakeDaemon("t0.1", "t0.2", "t0.3")
    entries, _client = MenuDoubles.entries(daemon)

    async def clicks() -> None:
        for _ in range(3):
            await entries.clicked("terminal")

    asyncio.run(clicks())
    assert daemon.started == ["t0.1", "t0.2", "t0.3"]


@pytest.mark.parametrize(
    ("callback", "launcher"), [("terminal", ""), ("launcher:htop", "htop")]
)
def test_a_click_names_its_launcher_and_carries_no_command(
    callback: str, launcher: str
) -> None:
    daemon = FakeDaemon("t0.1")
    entries, _client = MenuDoubles.entries(daemon)
    asyncio.run(entries.clicked(callback))
    (request,) = daemon.requests
    assert (request.launcher, request.label) == (launcher, "")


def test_a_refused_start_is_logged_and_the_menu_survives() -> None:
    daemon = FakeDaemon()
    daemon.refuse("terminal session limit reached")
    menu, _client = MenuDoubles.menu(daemon)
    asyncio.run(menu._clicked("terminal"))
    assert daemon.started == []


def test_a_list_that_cannot_be_read_does_not_end_the_listen_leg() -> None:
    daemon = FakeDaemon()
    daemon.problems = ("",)  # the reply fails validation
    menu, client = MenuDoubles.menu(daemon)
    asyncio.run(menu._clicked("terminals-problems"))
    client.scene.show.assert_awaited_once()


def test_a_click_refused_at_the_limit_warns_without_a_traceback(
    caplog: pytest.LogCaptureFixture,
) -> None:
    daemon = FakeDaemon()
    daemon.refuse("terminal session limit reached")
    menu, _client = MenuDoubles.menu(daemon)
    asyncio.run(menu._clicked("terminal"))
    (record,) = caplog.records
    assert (record.levelno, record.exc_info) == (logging.WARNING, None)
    assert "terminal session limit reached" in record.getMessage()


def test_an_unexpected_listener_error_is_logged_and_the_menu_keeps_serving(
    caplog: pytest.LogCaptureFixture,
) -> None:
    menu, _client = MenuDoubles.menu(FakeDaemon())
    listener = Mock()
    listener.listen = AsyncMock(side_effect=ValueError("unknown frame"))

    async def scenario() -> bool:
        with patch.object(menu._clients, "listener", return_value=listener):
            task = asyncio.create_task(menu.serve())
            await asyncio.sleep(0.3)
            alive = not task.done()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        return alive

    assert asyncio.run(scenario())
    assert any(
        r.levelno >= logging.ERROR and "unknown frame" in str(r.exc_info)
        for r in caplog.records
    )


def test_a_keeper_that_ends_takes_the_menu_down_with_its_error() -> None:
    menu, _client = MenuDoubles.menu(FakeDaemon())

    async def forever() -> None:
        await asyncio.Event().wait()

    listener = Mock()
    listener.listen = AsyncMock(side_effect=forever)
    with (
        patch.object(menu._clients, "listener", return_value=listener),
        patch.object(
            menu._keeper,
            "serve",
            new=AsyncMock(side_effect=ProgrammerError("keeper bug")),
        ),
        pytest.raises(ProgrammerError, match="keeper bug"),
    ):
        asyncio.run(asyncio.wait_for(menu.serve(), timeout=5))


def test_an_owner_watch_that_fails_stops_the_helper_with_its_error() -> None:
    async def never() -> None:
        await asyncio.Event().wait()

    menu = Mock()
    menu.serve = AsyncMock(side_effect=never)
    with (
        patch.object(TerminalMenu, "local", return_value=menu),
        patch.object(
            TerminalRuntime,
            "wait_for_owner",
            new=AsyncMock(side_effect=OSError("owner watch broke")),
        ),
        pytest.raises(OSError, match="owner watch broke"),
    ):
        asyncio.run(asyncio.wait_for(MenuEntryPoint.serve(1), timeout=5))


def test_a_menu_that_ends_stops_the_helper_loudly() -> None:
    async def never(_parent: int) -> None:
        await asyncio.Event().wait()

    menu = Mock()
    menu.serve = AsyncMock(side_effect=ProgrammerError("menu bug"))
    with (
        patch.object(TerminalMenu, "local", return_value=menu),
        patch.object(TerminalRuntime, "wait_for_owner", side_effect=never),
        pytest.raises(ProgrammerError, match="menu bug"),
    ):
        asyncio.run(asyncio.wait_for(MenuEntryPoint.serve(1), timeout=5))


def test_a_reply_without_a_session_is_a_refusal() -> None:
    daemon = FakeDaemon()
    daemon.answer_new_with({})
    entries, _client = MenuDoubles.entries(daemon)
    with pytest.raises(SessionRefusedError, match="without a session"):
        asyncio.run(entries.clicked("terminal"))


def test_a_malformed_reply_does_not_stop_the_menu() -> None:
    daemon = FakeDaemon()
    daemon.answer_new_with({"session": 7})
    menu, _client = MenuDoubles.menu(daemon)
    asyncio.run(menu._clicked("terminal"))


def test_an_unreachable_daemon_does_not_stop_the_menu() -> None:
    daemon = FakeDaemon()
    daemon.go_away(OSError("daemon gone"))
    menu, _client = MenuDoubles.menu(daemon)
    asyncio.run(menu._clicked("terminal"))


@pytest.mark.parametrize(
    "error", [OSError("Hub absent"), HubUnavailableError("Hub absent")]
)
def test_listener_guard_does_not_drop_owner_on_registration_error(
    error: OSError,
) -> None:
    menu, client = MenuDoubles.menu(FakeDaemon())
    client.callback.register.side_effect = error

    async def scenario() -> bool:
        task = asyncio.create_task(menu._entries.serve())
        await menu._connected()
        await asyncio.sleep(0.05)
        alive = not task.done()
        task.cancel()
        return alive

    assert asyncio.run(scenario())


def test_a_hub_connect_asks_the_keeper_to_reconcile() -> None:
    menu, _client = MenuDoubles.menu(FakeDaemon())
    with patch.object(menu._keeper, "resync") as resync:
        asyncio.run(menu._connected())
    resync.assert_called_once_with()


@pytest.mark.parametrize("operation", ["register", "click", "listen"])
def test_listener_does_not_swallow_programmer_errors(operation: str) -> None:
    daemon = FakeDaemon()
    error = ProgrammerError("broken invariant")
    daemon.go_away(error)
    menu, client = MenuDoubles.menu(daemon)
    client.callback.register.side_effect = error
    with pytest.raises(ProgrammerError, match="broken invariant"):
        if operation == "register":
            asyncio.run(menu._entries.publish())
        elif operation == "click":
            asyncio.run(menu._clicked("terminal"))
        else:
            listener = Mock()
            listener.listen = AsyncMock(side_effect=error)
            with patch.object(menu._clients, "listener", return_value=listener):
                asyncio.run(menu.serve())


def test_menu_lifetime_does_not_idle_out_when_empty() -> None:
    lifetime = DaemonLifetime(None)
    assert not lifetime.expired(0, 0)
    assert not lifetime.expired(0, 0)


def test_unstarted_menu_process_close_is_safe() -> None:
    process = MenuProcess()
    process.close()
    process.close()


async def _connect_and_settle(menu: TerminalMenu) -> None:
    await menu._connected()
    await menu._service.settled()


def test_connecting_registers_the_terminal_service_fresh_each_time() -> None:
    menu, client = MenuDoubles.menu(FakeDaemon())
    asyncio.run(_connect_and_settle(menu))
    asyncio.run(_connect_and_settle(menu))
    assert client.service.register.await_args_list == [
        call("terminal"),
        call("terminal"),
    ]


def test_connecting_does_not_wait_for_the_service_registration() -> None:
    menu, client = MenuDoubles.menu(FakeDaemon())
    client.service.register = AsyncMock(
        return_value=OpError(code="rejected", reason="held", retryable=True)
    )

    async def scenario() -> bool:
        await menu._connected()  # returns while the Hub still refuses
        task = menu._service._task
        assert task is not None
        done = task.done()
        task.cancel()
        return done

    with patch("punt_lux.pty.service_registration.asyncio.sleep", new=AsyncMock()):
        assert not asyncio.run(scenario())


def test_a_lost_hub_connection_ends_the_registration_attempt() -> None:
    menu, client = MenuDoubles.menu(FakeDaemon())
    client.service.register = AsyncMock(
        return_value=OpError(code="rejected", reason="held", retryable=True)
    )
    listener = Mock()

    async def connect_then_lose() -> None:
        await menu._connected()
        await REAL_SLEEP(0)  # the registration task is retrying
        raise OSError("connection lost")

    listener.listen = AsyncMock(side_effect=connect_then_lose)

    async def scenario() -> bool:
        with patch.object(menu._clients, "listener", return_value=listener):
            task = asyncio.create_task(menu._listen())
            await REAL_SLEEP(0.05)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        registration = menu._service._task
        assert registration is not None
        await asyncio.gather(registration, return_exceptions=True)
        return registration.cancelled()

    with patch(
        "punt_lux.pty.service_registration.asyncio.sleep",
        new=AsyncMock(side_effect=_yield),
    ):
        assert asyncio.run(scenario())


def test_the_listener_hands_the_hub_the_request_handler() -> None:
    """Relayed requests reach the helper only if its listener was given a handler."""
    client = Mock()
    ends = EndServer(None)
    clients = TerminalClients(ends, LuxHome.resolve().pty_socket)
    handler = Mock()
    with patch(
        "punt_lux.pty.menu_clients.MaintenanceClient.connect", return_value=client
    ):
        clients.listener(Mock(), Mock(), handler)
    assert client.listener.call_args.kwargs["on_request"] is handler
    assert client.listener.call_args.kwargs["ends"] is ends


def test_a_daemon_change_republishes_the_launchers() -> None:
    menu, _client = MenuDoubles.menu(FakeDaemon())
    menu._keeper._on_launchers()
    assert menu._entries._stale.is_set()
