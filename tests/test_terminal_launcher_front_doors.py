"""One request gives one result through the CLI, REST, the library and MCP.

Everything in front of the relay is real: the CLI's arguments, the REST routes,
the client's HTTP calls, the MCP tools and the operations behind them.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from punt_lux.cli import terminal_launcher
from punt_lux.cli.terminal import terminal_app
from punt_lux.client._rest_transport import _RestTransport
from punt_lux.client.facade import LuxClient
from punt_lux.client.request_server import RequestRefusedError
from punt_lux.client.rest_transport import HttpResponse
from punt_lux.hub.client_calls import ClientCalls
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.services import ServiceOperations
from punt_lux.pty.relayed_request import RelayedRequest
from punt_lux.tools import tools as core
from punt_lux.tools.launcher_tools import LauncherTools
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.launcher_requests import (
    AddLauncherRequest,
    ListLaunchersRequest,
    RemoveLauncherRequest,
)
from punt_lux.wire.operations.service_results import RelayReply
from tests.client.test_rest_transport import SurfaceTransport
from tests.rest._fakes import (
    DEFAULT_IDENTITY_MODEL,
    ForbiddenPort,
    make_client,
    make_facade,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.client.rest_http_call import HttpCall
    from punt_lux.wire.operations.service_requests import RelayRequest
    from punt_lux.wire.ops.launchers import LauncherOps

TABLE = '[[launcher]]\nname = "my tool"\ncommand = "top"\n'
REPLIES: dict[str, dict[str, object]] = {
    "launcher_add": {"table": TABLE},
    "launcher_ls": {
        "launchers": ["htop", "my tool"],
        "added_count": 1,
        "path": "~/.punt-labs/lux/terminals.toml",
        "problem_count": 0,
        "problems": [],
        "elsewhere_count": 1,
        "host": "pembroke",
    },
    "launcher_remove": {},
}
LISTED = (
    "htop\nmy tool  (added)\n"
    "1 launcher is for other hosts; this machine is pembroke\n"
    "file: ~/.punt-labs/lux/terminals.toml"
)


@dataclass
class Doors:
    """The four front doors over one relay, and what reached it."""

    library: LuxClient
    asked: list[RelayRequest]
    replies: dict[str, dict[str, object] | OpError]


@pytest.fixture
def doors() -> Iterator[Doors]:
    surface = make_client()
    rest = _RestTransport(SurfaceTransport(surface), DEFAULT_IDENTITY_MODEL)
    found = Doors(LuxClient(rest, DEFAULT_IDENTITY_MODEL), [], dict(REPLIES))

    def relay(
        _services: ServiceOperations, request: RelayRequest, *, scope: Scope
    ) -> RelayReply | OpError:
        found.asked.append(request)
        reply = found.replies[request.operation]
        return reply if isinstance(reply, OpError) else RelayReply(payload=reply)

    def connect(**_: object) -> LauncherOps:
        return found.library.terminal.launcher.sync

    facade = make_facade(display_port=ForbiddenPort())
    with (
        patch.object(ServiceOperations, "relay", relay),
        patch.object(
            terminal_launcher,
            "connect_launcher",
            connect,
        ),
        patch.object(core, "OPERATIONS", facade),
        patch.object(core, "_identity", lambda: DEFAULT_IDENTITY_MODEL),
    ):
        yield found


def cli(*arguments: str) -> str:
    result = CliRunner().invoke(terminal_app, ["launcher", *arguments])
    return (result.stdout + result.stderr).removesuffix("\n")


def test_the_four_doors_list_alike(doors: Doors) -> None:
    launcher = doors.library.terminal.launcher.sync
    listed = launcher.list_launchers(ListLaunchersRequest(), scope=doors.library.scope)
    assert not isinstance(listed, OpError), listed

    assert cli("ls") == LauncherTools.ls() == LISTED
    assert listed.model_dump()["launchers"] == [
        {"name": "htop", "added": False, "folder": "", "project": ""},
        {"name": "my tool", "added": True, "folder": "", "project": ""},
    ]


def test_launcher_list_identifies_each_repeated_name(doors: Doors) -> None:
    doors.replies["launcher_ls"] = {
        **REPLIES["launcher_ls"],
        "launchers": ["Git", "Git", "Git"],
        "projects": ["/work/a", "/work/b"],
        "folders": ["", "", "Tools"],
        "added_count": 0,
    }
    assert cli("ls").splitlines()[:3] == [
        "Git  (project: /work/a)",
        "Git  (project: /work/b)",
        "Git  (folder: Tools)",
    ]


def test_the_four_doors_add_alike(doors: Doors) -> None:
    launcher = doors.library.terminal.launcher.sync
    request = AddLauncherRequest.parse("my tool", "top", "/tmp")
    added = launcher.add_launcher(request, scope=doors.library.scope)
    assert not isinstance(added, OpError), added

    said = cli("add", "my tool", "top", "--cwd", "/tmp")
    assert said == LauncherTools.add("my tool", "top", "/tmp")
    assert added.table in said + "\n"
    payloads = [dict(asked.payload) for asked in doors.asked]
    assert payloads == [{"name": "my tool", "command": "top", "cwd": "/tmp"}] * 3


def test_the_four_doors_remove_a_name_with_a_space(doors: Doors) -> None:
    launcher = doors.library.terminal.launcher.sync
    request = RemoveLauncherRequest.parse("my tool", "okinos")
    removed = launcher.remove_launcher(request, scope=doors.library.scope)
    assert not isinstance(removed, OpError), removed

    said = cli("remove", "my tool", "--host", "okinos")
    assert said == LauncherTools.remove("my tool", "okinos")
    assert said == "removed my tool on okinos"
    assert [dict(a.payload) for a in doors.asked] == [{"name": "my tool"}] * 3
    assert [a.host for a in doors.asked] == ["okinos"] * 3


@pytest.mark.parametrize("given", [".", "sub/dir"])
def test_the_cli_takes_a_relative_cwd_from_the_callers_directory(
    doors: Doors, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, given: str
) -> None:
    monkeypatch.chdir(tmp_path)

    cli("add", "x", "top", "--cwd", given)

    assert doors.asked[0].payload["cwd"] == str(Path.cwd() / given)


@pytest.mark.parametrize("given", ["~", "~/x", ""])
def test_the_cli_leaves_a_home_cwd_alone(doors: Doors, given: str) -> None:
    cli("add", "x", "top", "--cwd", given)

    assert doors.asked[0].payload["cwd"] == given


def test_a_relative_cwd_is_refused_where_nothing_can_resolve_it(doors: Doors) -> None:
    said = "cwd must be a full path or start with ~"

    assert cli("add", "x", "top", "--cwd", ".", "--host", "okinos") == f"error: {said}"
    assert AddLauncherRequest.parse("x", "top", ".") == OpError(
        code="invalid_request", reason=said
    )
    with pytest.raises(Exception, match=said):
        LauncherTools.add("x", "top", "sub")
    sent = doors.library.terminal.launcher.sync.add_launcher(
        AddLauncherRequest.parse("x", "top", "sub"), scope=doors.library.scope
    )
    assert isinstance(sent, OpError) and sent.reason == said
    assert doors.asked == []


def _unserved_sentence() -> str:
    """Return what a helper says of an operation it does not serve."""
    with pytest.raises(RequestRefusedError) as refused:
        RelayedRequest("terminal", "launcher_next", {}).control_request()
    return refused.value.reason


@pytest.mark.parametrize(
    ("named", "said"),
    [
        (("--host", "okinos"), "okinos: {} there"),
        ((), "{}"),
    ],
    ids=["named", "here"],
)
def test_an_older_helper_is_told_apart_from_a_refusal(
    doors: Doors, named: tuple[str, ...], said: str
) -> None:
    doors.replies["launcher_ls"] = OpError(
        code="not_found", reason=_unserved_sentence()
    )
    advice = "the terminal daemon is older than this Lux; run `lux terminal restart`"

    kept = (
        "Open terminals keep their programs, unless that daemon is too old to "
        "hand them over, which ends them"
    )
    assert cli("ls", *named) == f"error: {said.format(advice)}. {kept}"


@pytest.mark.parametrize(
    ("named", "lead", "command"),
    [
        (("--host", "okinos"), "okinos: ", "lux terminal launcher ls --host okinos"),
        ((), "", "lux terminal launcher ls"),
    ],
    ids=["named", "here"],
)
def test_advice_to_list_names_the_callers_host(
    doors: Doors, named: tuple[str, ...], lead: str, command: str
) -> None:
    missing = "no added launcher is called 'x'"
    doors.replies["launcher_remove"] = OpError(code="not_found", reason=missing)
    unanswered = "luxd-pty did not answer in time; the change may have been made"
    doors.replies["launcher_add"] = OpError(code="fault", reason=unanswered)

    assert cli("remove", "x", *named) == f"error: {lead}{missing}; see `{command}`"
    assert cli("add", "x", "top", *named) == (
        f"error: {lead}{unanswered}, check with `{command}`"
    )


def test_a_busy_provider_names_the_host_once(doors: Doors) -> None:
    busy = "provider busy: terminal on okinos"
    doors.replies["launcher_ls"] = OpError(code="rejected", reason=busy)

    assert cli("ls", "--host", "okinos") == f"error: {busy}"


def test_nothing_serving_says_to_check_the_name(doors: Doors) -> None:
    doors.replies["launcher_ls"] = OpError(
        code="provider_unavailable", reason="no client serves 'terminal' on 'x'"
    )

    assert cli("ls", "--host", "x") == (
        "error: no client serves 'terminal' on 'x'. Check the host name; if the "
        "terminal daemon is not running there, start it with `lux terminal install`"
    )


def test_every_launcher_call_outlasts_the_hubs_relay_deadline() -> None:
    sent: list[HttpCall] = []

    class Sent:
        def request(self, call: HttpCall) -> HttpResponse:
            sent.append(call)
            return HttpResponse(status=500, body=b"{}")

    client = LuxClient(
        _RestTransport(Sent(), DEFAULT_IDENTITY_MODEL), DEFAULT_IDENTITY_MODEL
    )
    launcher, scope = client.terminal.launcher.sync, client.scope
    launcher.add_launcher(AddLauncherRequest.parse("x", "top"), scope=scope)
    launcher.list_launchers(ListLaunchersRequest(), scope=scope)
    launcher.remove_launcher(RemoveLauncherRequest.parse("x"), scope=scope)

    assert [call.patience > ClientCalls.DEADLINE_S for call in sent] == [True] * 3


def test_only_a_launcher_route_blames_an_older_hub() -> None:
    class Bare:
        def request(self, call: HttpCall) -> HttpResponse:
            del call
            return HttpResponse(status=404, body=b'{"detail":"Not Found"}')

    client = LuxClient(
        _RestTransport(Bare(), DEFAULT_IDENTITY_MODEL), DEFAULT_IDENTITY_MODEL
    )

    listed = client.terminal.launcher.sync.list_launchers(
        ListLaunchersRequest(), scope=client.scope
    )

    assert listed == OpError(
        code="not_found",
        reason="this Lux Hub is older than the client; "
        "run `lux hub restart` on its host",
    )


def test_terminal_help_is_not_about_this_machine_only() -> None:
    said = CliRunner().invoke(terminal_app, ["--help"]).stdout

    assert "launchers" in said
    assert "Manage this machine" not in said


def test_an_unidentified_call_is_told_to_call_session_identify() -> None:
    facade = make_facade(display_port=ForbiddenPort())
    nobody = Scope.client_side(ConnectionId("mcp:nobody"))

    refused = facade.list_launchers(ListLaunchersRequest(), scope=nobody)

    assert isinstance(refused, OpError), refused
    assert refused.code == "identification_required"
    assert refused.reason.startswith("call session_identify first")
