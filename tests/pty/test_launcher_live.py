"""A launcher listed in terminals.toml starts on a running daemon."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.replies import FailureReply, SuccessReply
from punt_lux.wire.stream.session_requests import KillRequest, ListRequest
from tests.pty.test_server_live import hello
from tests.pty.wire_client import WireClient

pytestmark = pytest.mark.integration


def test_a_launcher_added_after_start_runs(daemon: Path, terminals_file: Path) -> None:
    client = WireClient(daemon)
    try:
        hello(client)
        terminals_file.write_text('[[launcher]]\nname = "naps"\ncommand = "sleep 30"\n')
        reply = client.request(NewRequest(2, launcher="naps"))
        assert isinstance(reply, SuccessReply), reply
        assert (reply.result["label"], reply.result["launcher"]) == ("naps", "naps")
        session = str(reply.result["session"])
        assert isinstance(client.request(KillRequest(3, session)), SuccessReply)
    finally:
        client.close()


def test_an_unknown_launcher_starts_nothing(daemon: Path, terminals_file: Path) -> None:
    terminals_file.write_text('[[launcher]]\nname = "naps"\ncommand = "sleep 30"\n')
    client = WireClient(daemon)
    try:
        hello(client)
        reply = client.request(NewRequest(2, launcher="nap", token="t-1"))
        assert isinstance(reply, FailureReply)
        assert reply.code == "not_found"
        listing = client.request(ListRequest(3))
        assert isinstance(listing, SuccessReply)
        assert listing.result["sessions"] == []
    finally:
        client.close()
