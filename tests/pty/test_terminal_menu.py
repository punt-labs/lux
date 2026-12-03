"""Each click starts a new shell; menu failures never drop the owner."""

from __future__ import annotations

import asyncio
import logging
from typing import cast
from unittest.mock import AsyncMock, Mock, call, patch

import pytest

from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.pty.daemon_exchange import DaemonExchange, SessionRefusedError
from punt_lux.pty.entry_runtime import TerminalRuntime
from punt_lux.pty.lifetime import DaemonLifetime
from punt_lux.pty.menu_clients import TerminalClients
from punt_lux.pty.menu_entry import MenuEntryPoint
from punt_lux.pty.menu_listener import TerminalMenu
from punt_lux.pty.menu_process import MenuProcess
from punt_lux.pty.menu_projection import TerminalProjection
from punt_lux.wire.operations import OpError
from tests.pty.fake_daemon import FakeDaemon


class MenuDoubles:
    @staticmethod
    def clients() -> tuple[TerminalClients, Mock]:
        client = Mock()
        client.callback.register = AsyncMock(return_value=Mock())
        client.service.register = AsyncMock(return_value=Mock())
        factory = Mock(spec=TerminalClients)
        factory.client.return_value = client
        return cast("TerminalClients", factory), client

    @staticmethod
    def menu(daemon: FakeDaemon) -> tuple[TerminalMenu, Mock]:
        factory, client = MenuDoubles.clients()
        return TerminalMenu(factory, cast("DaemonExchange", daemon)), client

    @staticmethod
    def projection(daemon: FakeDaemon) -> tuple[TerminalProjection, Mock]:
        factory, client = MenuDoubles.clients()
        return TerminalProjection(factory, cast("DaemonExchange", daemon)), client


def test_registration_names_the_entry_and_starts_no_shell() -> None:
    daemon = FakeDaemon()
    projection, client = MenuDoubles.projection(daemon)
    asyncio.run(projection.connected())
    client.callback.register.assert_awaited_once_with("terminal", "New terminal")
    assert daemon.started == []


def test_registration_carries_no_frame_id_so_every_click_runs() -> None:
    projection, client = MenuDoubles.projection(FakeDaemon())
    asyncio.run(projection.connected())
    args, kwargs = client.callback.register.await_args
    assert "frame_id" not in kwargs
    assert len(args) == 2


def test_an_unknown_callback_starts_nothing() -> None:
    daemon = FakeDaemon()
    projection, _client = MenuDoubles.projection(daemon)
    asyncio.run(projection.clicked("unknown"))
    assert daemon.started == []


def test_each_click_starts_a_new_session() -> None:
    daemon = FakeDaemon("t0.1", "t0.2", "t0.3")
    projection, _client = MenuDoubles.projection(daemon)

    async def clicks() -> None:
        for _ in range(3):
            await projection.clicked("terminal")

    asyncio.run(clicks())
    assert daemon.started == ["t0.1", "t0.2", "t0.3"]


def test_a_click_names_no_launcher_and_carries_no_command() -> None:
    daemon = FakeDaemon("t0.1")
    projection, _client = MenuDoubles.projection(daemon)
    asyncio.run(projection.clicked("terminal"))
    (request,) = daemon.requests
    assert (request.launcher, request.label) == ("", "")


def test_a_refused_start_is_logged_and_the_menu_survives() -> None:
    daemon = FakeDaemon()
    daemon.refuse("terminal session limit reached")
    menu, _client = MenuDoubles.menu(daemon)
    asyncio.run(menu._clicked("terminal"))
    assert daemon.started == []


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
    projection, _client = MenuDoubles.projection(daemon)
    with pytest.raises(SessionRefusedError, match="without a session"):
        asyncio.run(projection.clicked("terminal"))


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
    asyncio.run(menu._connected())


def test_a_hub_connect_asks_the_keeper_to_reconcile() -> None:
    menu, _client = MenuDoubles.menu(FakeDaemon())
    with patch.object(menu._keeper, "resync") as resync:
        asyncio.run(menu._connected())
    resync.assert_called_once_with()


@pytest.mark.parametrize("operation", ["connect", "click", "listen"])
def test_listener_does_not_swallow_programmer_errors(operation: str) -> None:
    daemon = FakeDaemon()
    error = ProgrammerError("broken invariant")
    daemon.go_away(error)
    menu, client = MenuDoubles.menu(daemon)
    client.callback.register.side_effect = error
    with pytest.raises(ProgrammerError, match="broken invariant"):
        if operation == "connect":
            asyncio.run(menu._connected())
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


def _refusal(code: str, *, retryable: bool) -> OpError:
    return OpError(
        code=code,  # type: ignore[arg-type]
        reason="another connection serves it",
        retryable=retryable,
    )


async def _connect_and_settle(projection: TerminalProjection) -> None:
    await projection.connected()
    await projection._service.settled()


def test_connecting_registers_the_terminal_service_fresh_each_time() -> None:
    projection, client = MenuDoubles.projection(FakeDaemon())
    asyncio.run(_connect_and_settle(projection))
    asyncio.run(_connect_and_settle(projection))
    assert client.service.register.await_args_list == [
        call("terminal"),
        call("terminal"),
    ]


def test_a_held_service_registration_is_retried_until_it_is_accepted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A reconnect can reach the Hub before it has freed the old leg's key."""
    projection, client = MenuDoubles.projection(FakeDaemon())
    held = _refusal("rejected", retryable=True)
    client.service.register = AsyncMock(side_effect=[held, held, held, Mock()])
    with (
        patch("punt_lux.pty.service_registration.asyncio.sleep", new=AsyncMock()),
        caplog.at_level(logging.INFO, logger="punt_lux.pty.service_registration"),
    ):
        asyncio.run(_connect_and_settle(projection))
    assert client.service.register.await_count == 4
    assert caplog.text.count("retrying") == 1  # the first failure, logged once
    assert "registered after 4 attempts" in caplog.text


def test_a_service_held_for_longer_than_any_fixed_budget_is_still_retried() -> None:
    projection, client = MenuDoubles.projection(FakeDaemon())
    held = _refusal("rejected", retryable=True)
    client.service.register = AsyncMock(side_effect=[held] * 40 + [Mock()])
    with patch("punt_lux.pty.service_registration.asyncio.sleep", new=AsyncMock()):
        asyncio.run(_connect_and_settle(projection))
    assert client.service.register.await_count == 41


def test_the_retry_delay_doubles_to_a_cap() -> None:
    projection, client = MenuDoubles.projection(FakeDaemon())
    held = _refusal("rejected", retryable=True)
    client.service.register = AsyncMock(side_effect=[held] * 9 + [Mock()])
    with patch(
        "punt_lux.pty.service_registration.asyncio.sleep", new=AsyncMock()
    ) as sleep:
        asyncio.run(_connect_and_settle(projection))
    delays = [c.args[0] for c in sleep.await_args_list]
    assert delays == [0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 30.0, 30.0, 30.0]


@pytest.mark.parametrize("code", ["push_required", "identification_required"])
def test_a_refusal_that_can_never_pass_is_reported_once_with_its_code(
    code: str, caplog: pytest.LogCaptureFixture
) -> None:
    projection, client = MenuDoubles.projection(FakeDaemon())
    client.service.register = AsyncMock(return_value=_refusal(code, retryable=False))
    with (
        patch("punt_lux.pty.service_registration.asyncio.sleep", new=AsyncMock()),
        caplog.at_level(logging.ERROR, logger="punt_lux.pty.service_registration"),
    ):
        asyncio.run(_connect_and_settle(projection))
    assert client.service.register.await_count == 1
    assert code in caplog.text
    assert "another connection may hold" not in caplog.text
    client.callback.register.assert_awaited_once()


def test_the_menu_is_served_while_registration_is_still_retrying() -> None:
    projection, client = MenuDoubles.projection(FakeDaemon())
    client.service.register = AsyncMock(
        return_value=_refusal("rejected", retryable=True)
    )

    async def scenario() -> bool:
        await projection.connected()  # returns without waiting for the Hub
        task = projection._service._task
        assert task is not None
        done = task.done()
        task.cancel()
        return done

    with patch("punt_lux.pty.service_registration.asyncio.sleep", new=AsyncMock()):
        assert not asyncio.run(scenario())


def test_the_listener_hands_the_hub_the_request_handler() -> None:
    """Relayed requests reach the helper only if its listener was given a handler."""
    client = Mock()
    clients = TerminalClients()
    handler = Mock()
    with patch("punt_lux.pty.menu_clients.LuxClient.for_identity", return_value=client):
        clients.listener(Mock(), Mock(), handler)
    assert client.listener.call_args.kwargs["on_request"] is handler
