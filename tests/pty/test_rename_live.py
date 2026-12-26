"""A rename sent over the real socket changes a live session's label."""

from __future__ import annotations

import shlex
import sys
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.wire.stream.control import WIRE_VERSION
from punt_lux.wire.stream.hello import HelloRequest
from punt_lux.wire.stream.rename_request import (
    Renamed,
    RenameRefused,
    RenameRequest,
)
from punt_lux.wire.stream.replies import SuccessReply
from punt_lux.wire.stream.session_events import SessionEvent
from punt_lux.wire.stream.session_requests import ListRequest, WatchRequest
from tests.pty.launchers import Launch
from tests.pty.wire_client import WireClient

pytestmark = pytest.mark.integration


def _connect(daemon: Path) -> WireClient:
    client = WireClient(daemon)
    hello = HelloRequest(1, WIRE_VERSION, snapshot_version())
    assert isinstance(client.request(hello), SuccessReply)
    return client


def _labels(client: WireClient, request_id: int) -> list[object]:
    reply = client.request(ListRequest(request_id))
    assert isinstance(reply, SuccessReply)
    sessions = reply.result["sessions"]
    assert isinstance(sessions, list)
    return [session["label"] for session in sessions]


def test_rename_changes_the_label_and_watchers_hear_it(
    daemon: Path, launch: Launch
) -> None:
    command = shlex.join([sys.executable, "-u", "-c", "import time; time.sleep(30)"])
    session = launch.session(command)
    watcher, display = _connect(daemon), _connect(daemon)
    try:
        assert isinstance(watcher.request(WatchRequest(2)), SuccessReply)
        rename = RenameRequest(3, session, "deploys")
        assert rename.answered_by(display.request(rename)) == Renamed("deploys")
        heard = SessionEvent.decode(watcher.next(0).payload)
        assert heard == SessionEvent("renamed", session, "deploys")
        assert _labels(display, 4) == ["deploys"]
    finally:
        watcher.close()
        display.close()


def test_a_refused_name_answers_and_keeps_the_connection(
    daemon: Path, launch: Launch
) -> None:
    command = shlex.join([sys.executable, "-u", "-c", "import time; time.sleep(30)"])
    session = launch.session(command)
    display = _connect(daemon)
    try:
        for request_id, target, label, reason in (
            (2, session, "x" * 65, "longer than 64 characters"),
            (3, "t0.999", "gone", "this terminal has closed"),
        ):
            rename = RenameRequest(request_id, target, label)
            answer = rename.answered_by(display.request(rename))
            assert isinstance(answer, RenameRefused)
            assert reason in answer.reason
        assert _labels(display, 4) == ["test-1"]
    finally:
        display.close()
