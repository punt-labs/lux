"""Real Hub, daemon and helper: a relayed terminal request reaches the daemon."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

pytest.importorskip("pyghostty")

from punt_lux.hub.hub_composition import HubComposition
from punt_lux.hub.hub_store_factory import hub_lifecycle
from punt_lux.hub.service_registry import ServiceKey
from punt_lux.hub.terminal_maintenance import TerminalMaintenance
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.local_host import LocalHost
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations import OpError
from punt_lux.wire.operations.service_requests import RelayRequest
from punt_lux.wire.operations.service_results import RelayReply
from tests.live_luxd import running_luxd, until
from tests.pty.private_account import private_account

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.operations.facade import Operations

pytestmark = pytest.mark.integration

_CALLER = Scope.in_process(ConnectionId("relay-probe"))


def _relay(
    ops: Operations, operation: str, payload: Mapping[str, object]
) -> RelayReply | OpError:
    request = RelayRequest(
        service="terminal", operation=operation, payload=dict(payload)
    )
    return ops.relay(request, scope=_CALLER)


def _sessions(ops: Operations) -> list[dict[str, object]]:
    """The daemon's session list, as relayed through the Hub."""
    return cast("list[dict[str, object]]", _reply(ops, "ls")["sessions"])


def _reply(ops: Operations, operation: str, **payload: object) -> dict[str, object]:
    reply = _relay(ops, operation, payload)
    assert isinstance(reply, RelayReply), reply
    return reply.payload


def test_the_hub_relays_terminal_requests_to_the_real_daemon() -> None:
    # A unix socket path is limited to about 104 characters on macOS, so the home
    # directory is a short mkdtemp, not pytest's tmp_path.
    home = Path(tempfile.mkdtemp(prefix="lux-"))
    with running_luxd() as port:
        state = home / ".punt-labs/lux"
        state.mkdir(mode=0o700, parents=True)
        TerminalMaintenance.publish(state)
        (state / "hub.port").write_text(str(port))
        path = home / "p.sock"
        env = {
            **os.environ,
            **private_account(home),
            "XDG_RUNTIME_DIR": str(home),
            "LUX_SOCKET": str(home / "display.sock"),
            "LUX_PTY_SOCKET": str(path),
        }
        env.pop("LUX_PTY_NO_MENU", None)
        process = subprocess.Popen(
            [sys.executable, "-m", "punt_lux.pty", "--socket", str(path)],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:
            ops = HubComposition.operations()
            declared = ops.identify(
                {"kind": "cli", "name": "relay-probe"}, scope=_CALLER
            )
            assert not isinstance(declared, OpError), declared
            until(
                lambda: any(
                    entry.service == "terminal"
                    for entry in ops.list_services(scope=_CALLER).services
                ),
                timeout=10,
            )
            provider = ClientIdentity.terminal_daemon(30, socket=str(path.resolve()))
            key = ServiceKey("terminal", LocalHost.name())
            assert dict(hub_lifecycle.services())[key] == provider.connection_id
            assert (
                ops.identity_of(scope=Scope.in_process(provider.connection_id))
                == provider
            )

            assert _reply(ops, "ls") == {"sessions": []}

            started = _reply(ops, "new", label="relayed", token="relay-token-1")
            session = started["session"]
            assert started["label"] == "relayed"
            assert [s["session"] for s in _sessions(ops)] == [session]

            repeated = _reply(ops, "new", label="relayed", token="relay-token-1")
            assert repeated["session"] == session
            assert len(_sessions(ops)) == 1

            refused = _relay(ops, "new", {"command": "id"})
            assert isinstance(refused, OpError)
            assert refused.code == "invalid_request"
            assert len(_sessions(ops)) == 1

            tokenless = _relay(ops, "new", {"label": "no-token"})
            assert isinstance(tokenless, OpError)
            assert tokenless.code == "invalid_request"
            assert len(_sessions(ops)) == 1

            missing = _relay(ops, "kill", {"session": "t0.nonesuch"})
            assert isinstance(missing, OpError)
            assert missing.code == "not_found"

            assert _reply(ops, "kill", session=session) == {}
            until(lambda: _sessions(ops) == [], timeout=10)
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
            assert process.stderr is not None
            errors = process.stderr.read().decode()
            process.stderr.close()
            shutil.rmtree(home, ignore_errors=True)
            assert process.returncode == 0, errors
