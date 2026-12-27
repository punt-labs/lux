"""The terminal helper answers relayed requests from the daemon, and only those."""

from __future__ import annotations

import asyncio
import socket
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Self

import pytest

pytest.importorskip("pyghostty")

from punt_lux.client.request_server import RequestRefusedError, RequestServer
from punt_lux.pty import daemon_exchange
from punt_lux.pty.daemon_exchange import (
    DaemonExchange,
    RetryableRefusalError,
    SessionRefusedError,
)
from punt_lux.pty.terminal_requests import TerminalRequests
from punt_lux.wire.model.messages.relay_frames import (
    RefusalFrame,
    ReplyFrame,
    RequestFrame,
)
from punt_lux.wire.stream.control import ControlRequest
from punt_lux.wire.stream.launcher_changes import (
    LauncherAddRequest,
    LauncherRemoveRequest,
)
from punt_lux.wire.stream.launcher_requests import LauncherListRequest
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.replies import SuccessReply
from punt_lux.wire.stream.session_requests import KillRequest, ListRequest

if TYPE_CHECKING:
    from punt_lux.wire.stream.failure_code import FailureCode

SESSION: dict[str, object] = {"session": "t0.1", "label": "build", "launcher": ""}


class Daemon(DaemonExchange):
    """An exchange that records what it was asked and answers from a script."""

    _asked: list[ControlRequest]
    _result: dict[str, object]
    _failure: Exception | None

    def __new__(cls, result: dict[str, object] | None = None) -> Self:
        self = super().__new__(cls, Path("unused"))
        self._asked = []
        self._result = SESSION if result is None else result
        self._failure = None
        return self

    @property
    def asked(self) -> list[ControlRequest]:
        return self._asked

    def fail_with(self, failure: Exception) -> None:
        self._failure = failure

    def ask(self, request: ControlRequest) -> SuccessReply:
        self._asked.append(request)
        if self._failure is not None:
            raise self._failure
        return SuccessReply(request.request_id, self._result)


def serve(
    daemon: Daemon,
    operation: str,
    payload: dict[str, object],
    service: str = "terminal",
) -> dict[str, object]:
    return dict(TerminalRequests(daemon).serve(service, operation, payload))


def refusal_of(
    daemon: Daemon,
    operation: str,
    payload: dict[str, object],
    service: str = "terminal",
) -> RequestRefusedError:
    with pytest.raises(RequestRefusedError) as refused:
        serve(daemon, operation, payload, service)
    return refused.value


def test_a_new_asks_the_daemon_for_a_session_and_returns_its_description() -> None:
    daemon = Daemon()
    reply = serve(
        daemon,
        "new",
        {"label": "build", "launcher": "", "token": "abc123", "cols": 100, "rows": 30},
    )
    assert reply == SESSION
    (asked,) = daemon.asked
    assert isinstance(asked, NewRequest)
    assert (asked.label, asked.launcher, asked.token) == ("build", "", "abc123")
    assert (asked.cols, asked.rows) == (100, 30)


def test_a_new_with_only_a_token_asks_for_the_defaults() -> None:
    daemon = Daemon()
    serve(daemon, "new", {"token": "abc123"})
    (asked,) = daemon.asked
    assert isinstance(asked, NewRequest)
    assert (asked.label, asked.launcher, asked.token) == ("", "", "abc123")


@pytest.mark.parametrize("payload", [{}, {"token": ""}, {"label": "build"}])
def test_a_relayed_new_without_a_token_is_invalid_so_a_retry_cannot_launch_twice(
    payload: dict[str, object],
) -> None:
    daemon = Daemon()
    refused = refusal_of(daemon, "new", payload)
    assert refused.code == "invalid_request"
    assert "token" in refused.reason
    assert daemon.asked == []


@pytest.mark.parametrize(
    "payload",
    [
        {"command": "/bin/sh -c 'rm -rf ~'"},
        {"label": "x", "command": "tail -f build.log"},
        {"unexpected": 1},
    ],
)
def test_a_new_carrying_a_command_or_any_unknown_field_is_invalid(
    payload: dict[str, object],
) -> None:
    daemon = Daemon()
    assert refusal_of(daemon, "new", payload).code == "invalid_request"
    assert daemon.asked == []


@pytest.mark.parametrize(
    "payload",
    [
        {"label": 5},
        {"launcher": "x" * 65},
        {"token": "not a token"},
        {"cols": 0},
        {"rows": "tall"},
    ],
)
def test_a_new_with_a_malformed_field_is_invalid_and_never_reaches_the_daemon(
    payload: dict[str, object],
) -> None:
    daemon = Daemon()
    assert refusal_of(daemon, "new", payload).code == "invalid_request"
    assert daemon.asked == []


@pytest.mark.parametrize(
    "payload", [{"session": "t0.1", "id": 99}, {"session": "t0.1", "op": "new"}]
)
def test_a_kill_cannot_override_the_envelope_fields(
    payload: dict[str, object],
) -> None:
    daemon = Daemon()
    assert refusal_of(daemon, "kill", payload).code == "invalid_request"
    assert daemon.asked == []


@pytest.mark.parametrize("operation", ["new", "ls", "kill"])
def test_the_refusal_caps_the_field_names_a_caller_chose(operation: str) -> None:
    daemon = Daemon()
    hostile = "x\ny" * 4000
    payload: dict[str, object] = {"token": "abc", "session": "t0.1", hostile: 1}
    reason = refusal_of(daemon, operation, payload).reason
    assert "\n" not in reason
    assert len(reason) < 400


def test_ls_returns_the_daemons_sessions() -> None:
    daemon = Daemon({"sessions": [SESSION]})
    assert serve(daemon, "ls", {}) == {"sessions": [SESSION]}
    assert isinstance(daemon.asked[0], ListRequest)


@pytest.mark.parametrize("payload", [{"x": 1}, {"session": "t0.1"}])
def test_an_ls_carrying_any_field_is_invalid_and_never_reaches_the_daemon(
    payload: dict[str, object],
) -> None:
    daemon = Daemon()
    assert refusal_of(daemon, "ls", payload).code == "invalid_request"
    assert daemon.asked == []


def test_kill_asks_the_daemon_to_end_that_session() -> None:
    daemon = Daemon({})
    assert serve(daemon, "kill", {"session": "t0.1"}) == {}
    (asked,) = daemon.asked
    assert isinstance(asked, KillRequest)
    assert asked.session == "t0.1"


@pytest.mark.parametrize("payload", [{}, {"session": 5}, {"session": "a/b"}])
def test_a_kill_without_a_usable_session_is_invalid(payload: dict[str, object]) -> None:
    daemon = Daemon()
    assert refusal_of(daemon, "kill", payload).code == "invalid_request"
    assert daemon.asked == []


@pytest.mark.parametrize("code", ["rejected", "invalid_request", "not_found", "fault"])
def test_the_daemons_failure_code_and_reason_reach_the_caller_unchanged(
    code: FailureCode,
) -> None:
    daemon = Daemon()
    daemon.fail_with(RetryableRefusalError.coded("the daemon's reason", code))
    refused = refusal_of(daemon, "ls", {})
    assert (refused.code, refused.reason) == (code, "the daemon's reason")


def test_a_permanent_refusal_keeps_its_code_too() -> None:
    daemon = Daemon()
    daemon.fail_with(SessionRefusedError.coded("no such session", "not_found"))
    refused = refusal_of(daemon, "kill", {"session": "t0.9"})
    assert (refused.code, refused.reason) == ("not_found", "no such session")


def test_a_retryable_daemon_refusal_stays_retryable_through_the_relay() -> None:
    daemon = Daemon()
    daemon.fail_with(RetryableRefusalError.coded("session limit", "rejected"))
    assert refusal_of(daemon, "ls", {}).retryable


def test_a_permanent_daemon_refusal_stays_permanent_through_the_relay() -> None:
    daemon = Daemon()
    daemon.fail_with(SessionRefusedError.coded("no such session", "not_found"))
    assert not refusal_of(daemon, "kill", {"session": "t0.9"}).retryable


def test_an_unreachable_daemon_is_a_fault_naming_the_failure() -> None:
    daemon = Daemon()
    daemon.fail_with(ConnectionRefusedError("socket gone"))
    refused = refusal_of(daemon, "ls", {})
    assert refused.code == "fault"
    assert "luxd-pty" in refused.reason


@pytest.mark.parametrize("operation", ["rename", "open", "launcher_edit", "nonsense"])
def test_an_operation_the_helper_does_not_serve_is_not_found(operation: str) -> None:
    daemon = Daemon()
    assert refusal_of(daemon, operation, {}).code == "not_found"
    assert daemon.asked == []


@pytest.mark.parametrize(
    ("operation", "payload", "expected"),
    [
        ("launcher_ls", {}, LauncherListRequest(2)),
        (
            "launcher_add",
            {"name": "top", "command": "top", "cwd": ""},
            LauncherAddRequest(2, "top", "top"),
        ),
        ("launcher_remove", {"name": "top"}, LauncherRemoveRequest(2, "top")),
    ],
)
def test_a_launcher_operation_reaches_the_daemon_as_its_request(
    operation: str, payload: dict[str, object], expected: object
) -> None:
    daemon = Daemon()
    serve(daemon, operation, payload)
    assert daemon.asked == [expected]


def test_a_request_for_another_service_is_not_found() -> None:
    daemon = Daemon()
    assert refusal_of(daemon, "ls", {}, service="album").code == "not_found"
    assert daemon.asked == []


def test_served_through_the_request_server_a_reply_frame_comes_back() -> None:
    """The same handler, behind the real server, answers with the wire frames."""
    sent: list[str] = []

    class Wire:
        async def send(self, text: str, /) -> None:
            sent.append(text)

    server = RequestServer(TerminalRequests(Daemon()).serve)
    server.bind(Wire())
    frame = RequestFrame(
        request_id="c1.1", service="terminal", operation="ls", payload={}
    )
    asyncio.run(server.serve(frame))
    assert ReplyFrame.model_validate_json(sent[0]).request_id == "c1.1"

    sent.clear()
    bad = RequestFrame(
        request_id="c1.2",
        service="terminal",
        operation="new",
        payload={"command": "id"},
    )
    asyncio.run(server.serve(bad))
    refusal = RefusalFrame.model_validate_json(sent[0])
    assert (refusal.request_id, refusal.code) == ("c1.2", "invalid_request")


def test_a_retryable_refusal_reaches_the_hub_as_a_retryable_frame() -> None:
    sent: list[str] = []
    daemon = Daemon()
    daemon.fail_with(RetryableRefusalError.coded("session limit", "rejected"))

    class Wire:
        async def send(self, text: str, /) -> None:
            sent.append(text)

    server = RequestServer(TerminalRequests(daemon).serve)
    server.bind(Wire())
    frame = RequestFrame(
        request_id="c1.3", service="terminal", operation="ls", payload={}
    )
    asyncio.run(server.serve(frame))
    refusal = RefusalFrame.model_validate_json(sent[0])
    assert (refusal.code, refusal.retryable) == ("rejected", True)


RESTART = (
    "luxd-pty did not answer in time; run `lux terminal restart`. "
    "If that gets no answer either, `lux terminal restart --end-programs` ends "
    "the programs in its open terminals"
)


@pytest.mark.parametrize("operation", ["launcher_add", "launcher_remove"])
def test_a_daemon_that_did_not_answer_may_have_made_the_change(operation: str) -> None:
    daemon = Daemon()
    daemon.fail_with(TimeoutError("luxd-pty did not answer"))
    payload: dict[str, object] = {"name": "top"}
    if operation == "launcher_add":
        payload |= {"command": "top", "cwd": ""}

    refused = refusal_of(daemon, operation, payload)

    assert refused.reason == (
        "luxd-pty did not answer in time; the change may have been made"
    )
    assert not refused.retryable


@pytest.mark.parametrize("operation", ["ls", "launcher_ls"])
def test_a_list_that_was_not_answered_says_to_restart(operation: str) -> None:
    daemon = Daemon()
    daemon.fail_with(TimeoutError("luxd-pty did not answer"))

    assert refusal_of(daemon, operation, {}).reason == RESTART


def test_a_daemon_that_never_greets_says_to_restart_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(daemon_exchange, "TIMEOUT_S", 0.3)
    with tempfile.TemporaryDirectory(prefix="lxpty-", dir="/tmp") as root:
        path = Path(root) / "pty.sock"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as silent:
            silent.bind(str(path))
            silent.listen()  # the kernel accepts; nothing ever replies
            with pytest.raises(RequestRefusedError) as refused:
                TerminalRequests(DaemonExchange(path)).serve(
                    "terminal", "launcher_remove", {"name": "top"}
                )

    assert (refused.value.reason, refused.value.retryable) == (RESTART, True)
