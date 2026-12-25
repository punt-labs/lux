"""``terminal launcher add|ls|remove`` through each door, over a stub relay.

The relay stands in for the helper and its daemon; everything in front of it is
real: the request models, the operations, the command classes and each adapter.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Literal, Self, cast

import pytest

from punt_lux.commands import Ctx
from punt_lux.commands.terminal_launcher_add import terminal_launcher_add
from punt_lux.commands.terminal_launcher_ls import terminal_launcher_ls
from punt_lux.commands.terminal_launcher_remove import terminal_launcher_remove
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.launchers import LauncherOperations
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.launcher_requests import (
    AddLauncherRequest,
    ListLaunchersRequest,
    RemoveLauncherRequest,
)
from punt_lux.wire.operations.service_results import RelayReply

if TYPE_CHECKING:
    from punt_lux.operations.services import ServiceOperations
    from punt_lux.wire.operations.service_requests import RelayRequest
    from punt_lux.wire.ops.launchers import LauncherOps

SCOPE = Scope.client_side(ConnectionId("cli:test"))
TABLE = '[[launcher]]\nname = "claude"\ncommand = "claude"\n'
LISTING: dict[str, object] = {
    "launchers": ["htop", "claude"],
    "added_count": 1,
    "path": "~/.punt-labs/lux/terminals.toml",
    "problem_count": 3,
    "problems": ["launcher 2: it has no name"],
}


class Relay:
    """Answer every relayed request with one reply, keeping what was asked."""

    asked: list[RelayRequest]
    _reply: RelayReply | OpError

    def __new__(cls, reply: RelayReply | OpError) -> Self:
        self = super().__new__(cls)
        self._reply, self.asked = reply, []
        return self

    def relay(self, request: RelayRequest, *, scope: Scope) -> RelayReply | OpError:
        self.asked.append(request)
        return self._reply


def ctx(relay: Relay) -> Ctx[LauncherOps]:
    ops = LauncherOperations(cast("ServiceOperations", relay))
    return Ctx(ops=ops, identity=ClientIdentity(kind="cli", name="test"))


def test_add_with_no_host_prints_the_plain_text_and_table() -> None:
    relay = Relay(RelayReply(payload={"table": TABLE}))
    request = AddLauncherRequest.parse("claude", "claude")

    result = asyncio.run(terminal_launcher_add(ctx(relay), request, scope=SCOPE))

    assert result.text == (
        "added claude until the terminal daemon stops.\n"
        "To keep it, paste this into ~/.punt-labs/lux/terminals.toml:\n\n" + TABLE
    )
    (asked,) = relay.asked
    assert (asked.service, asked.operation, asked.host, asked.payload) == (
        "terminal",
        "launcher_add",
        None,
        {"name": "claude", "command": "claude", "cwd": ""},
    )


def test_ls_marks_the_added_ones_and_shows_the_problems() -> None:
    relay = Relay(RelayReply(payload=LISTING))

    result = asyncio.run(
        terminal_launcher_ls(ctx(relay), ListLaunchersRequest(), scope=SCOPE)
    )

    assert result.text.splitlines() == [
        "htop",
        "claude  (added)",
        "file: ~/.punt-labs/lux/terminals.toml",
        "3 problems in the file:",
        "  launcher 2: it has no name",
        "  and 2 more",
    ]


def test_remove_says_what_was_removed() -> None:
    relay = Relay(RelayReply(payload={}))
    request = RemoveLauncherRequest.parse("claude")

    result = asyncio.run(terminal_launcher_remove(ctx(relay), request, scope=SCOPE))

    assert result.text == "removed claude"


def test_a_refusal_reaches_the_caller_in_the_daemons_words() -> None:
    reason = "runtime launchers are off; set allow_runtime_launchers = true in x"
    relay = Relay(OpError(code="rejected", reason=reason))
    request = AddLauncherRequest.parse("claude", "claude")

    result = asyncio.run(terminal_launcher_add(ctx(relay), request, scope=SCOPE))

    assert (result.error, result.text) == (True, f"error: {reason}")


@pytest.mark.parametrize("payload", [{}, {"launchers": "x"}])
def test_an_unreadable_reply_is_a_fault(payload: dict[str, object]) -> None:
    ops = LauncherOperations(
        cast("ServiceOperations", Relay(RelayReply(payload=payload)))
    )

    result = ops.list_launchers(ListLaunchersRequest(), scope=SCOPE)

    assert isinstance(result, OpError)
    assert result.code == "fault"


def test_no_daemon_names_the_command_that_starts_it() -> None:
    relay = Relay(
        OpError(
            code="provider_unavailable",
            reason="no client serves 'terminal' on 'x'; hosts that answer: none",
        )
    )

    result = asyncio.run(
        terminal_launcher_ls(ctx(relay), ListLaunchersRequest(), scope=SCOPE)
    )

    assert result.text == (
        "error: no client serves 'terminal' on 'x'; hosts that answer: none. "
        "Check the host name; if the terminal daemon is not running there, "
        "start it with `lux terminal install`"
    )


def test_add_on_a_named_host_says_whose_file_and_daemon() -> None:
    relay = Relay(RelayReply(payload={"table": TABLE}))
    request = AddLauncherRequest.parse("top", "top", host="okinos")

    result = asyncio.run(terminal_launcher_add(ctx(relay), request, scope=SCOPE))

    assert result.text == (
        "added top on okinos until the terminal daemon there stops.\n"
        "To keep it, paste this into ~/.punt-labs/lux/terminals.toml on okinos:"
        "\n\n" + TABLE
    )
    assert [asked.host for asked in relay.asked] == ["okinos"]


def test_ls_on_a_named_host_says_whose_file() -> None:
    relay = Relay(RelayReply(payload=LISTING))
    request = ListLaunchersRequest.parse("okinos")

    result = asyncio.run(terminal_launcher_ls(ctx(relay), request, scope=SCOPE))

    assert "file: ~/.punt-labs/lux/terminals.toml on okinos" in result.text


@pytest.mark.parametrize("code", ["rejected", "not_found", "invalid_request"])
def test_a_refusal_from_a_named_host_starts_with_it(
    code: Literal["rejected", "not_found", "invalid_request"],
) -> None:
    relay = Relay(OpError(code=code, reason="no"))
    ops = ctx(relay)

    texts = [
        asyncio.run(
            terminal_launcher_add(
                ops, AddLauncherRequest.parse("a", "a", host="okinos"), scope=SCOPE
            )
        ).text,
        asyncio.run(
            terminal_launcher_ls(ops, ListLaunchersRequest.parse("okinos"), scope=SCOPE)
        ).text,
        asyncio.run(
            terminal_launcher_remove(
                ops, RemoveLauncherRequest.parse("a", "okinos"), scope=SCOPE
            )
        ).text,
    ]

    assert texts == ["error: okinos: no"] * 3
