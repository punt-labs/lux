"""Drive all four blackboard adapters against one headless loopback Hub."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path

import anyio
import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import TextContent

from punt_lux.client.facade import LuxClient
from punt_lux.hub import hub_display
from punt_lux.hub.board_repair import BoardRepair
from punt_lux.hub.hub_composition import HubComposition
from punt_lux.hub.room_board import BoardSeat, RoomBoard
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.tools import tools
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.board import BoardPost, LocalBoard
from punt_lux.wire.operations.common import OpError
from tests.hub.test_board_repair import endpoint
from tests.hub.test_mcp_transport import _running_luxd

pytestmark = pytest.mark.integration


class LocalPlacement:
    """The test controls the current process independently of all HTTP inputs."""

    current: BoardSeat | None = None

    def hold(self, scope: Scope) -> nullcontext[BoardSeat | None]:
        assert scope.is_contact
        return nullcontext(self.current)


def _cli(*args: str) -> LocalBoard:
    result = subprocess.run(
        [str(Path(sys.executable).with_name("lux")), "board", *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    return LocalBoard.model_validate_json(result.stdout)


async def _mcp(url: str, parent: str) -> LocalBoard:
    async with (
        streamable_http_client(url + "/mcp") as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        await session.call_tool(
            "session_identify", {"kind": "mcp-session", "name": "agent"}
        )
        post = {
            "request_id": "fix",
            "kind": "proposed_fix",
            "payload": {"patch": "x"},
            "parent_id": parent,
        }
        forged = await session.call_tool(
            "board_append", {"post": {**post, "author": "other"}}
        )
        assert forged.is_error
        for tool, extra in (
            ("board_read", {"room_id": "gold"}),
            ("board_append", {"post": post, "author": "other"}),
        ):
            assert (await session.call_tool(tool, extra)).is_error
        receipt = await session.call_tool("board_append", {"post": post})
        assert not receipt.is_error, receipt.content
        result = await session.call_tool("board_read", {})
        assert not result.is_error, result.content
        (text,) = result.content
        assert isinstance(text, TextContent)
        return LocalBoard.model_validate_json(text.text)


def test_headless_board(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    placement = LocalPlacement()
    ports = replace(HubComposition.ports(), board_access=placement)
    monkeypatch.setattr(HubComposition, "ports", staticmethod(lambda: ports))
    monkeypatch.setattr(tools, "OPERATIONS", HubComposition.operations())
    before = hub_display.all_scene_ids()
    with _running_luxd() as port:
        paths = HubPaths()
        paths.prepare()
        paths.port_path.write_text(str(port))
        url = f"http://127.0.0.1:{port}"
        client = LuxClient.connect()
        assert isinstance(asyncio.run(client.board.read()), OpError)
        placement.current = BoardSeat("blue", "python-process", "layout")
        first = BoardPost(request_id="first", kind="failure", payload={"test": "x"})
        ack = asyncio.run(client.board.append(first))
        assert isinstance(ack, LocalBoard)
        assert ack == asyncio.run(client.board.read())
        assert ack.rows[0].author == "python-process"
        placement.current = BoardSeat("blue", "agent-process", "layout")
        shared = anyio.run(_mcp, url, ack.rows[0].entry_id)
        assert [row.author for row in shared.rows] == [
            "python-process",
            "agent-process",
        ]
        assert shared.rows[1].post.parent_id == ack.rows[0].entry_id
        peer_id = "c" * 32
        board = tools.OPERATIONS.board.store
        board.coverage.expect("layout", (peer_id,))
        partial = asyncio.run(client.board.read(after=ack.rows[0].entry_id))
        assert isinstance(partial, LocalBoard) and partial.rows == shared.rows[1:]
        assert partial.status == "Disconnected — updates may be missing"
        assert _cli("read", "--after", ack.rows[0].entry_id) == partial
        board.coverage.expect("layout", ())
        placement.current = BoardSeat("blue", "cli-process", "layout")
        assert _cli("read") == shared
        note = BoardPost(request_id="cli", kind="note", payload={"status": "tested"})
        assert _cli("append", note.model_dump_json()).rows[0].author == "cli-process"
        with httpx.Client(
            base_url=url, headers=ClientHeaders.to_wire(client.identity)
        ) as http:
            for verb in ("PUT", "PATCH", "DELETE"):
                assert http.request(verb, "/board").status_code == 405
            assert http.get("/board?room_id=gold").status_code == 422
            for key in ("room_id", "author"):
                assert (
                    http.post(
                        "/board", json={**note.model_dump(), key: "forged"}
                    ).status_code
                    == 422
                )
            assert http.post("/board", json=note.model_dump()).status_code == 200
            assert len(http.get("/board").json()["rows"]) == 3
            placement.current = None
            assert http.get("/board").status_code == 409
            assert http.post("/board", json=note.model_dump()).status_code == 409
        placement.current = BoardSeat("blue", "python-process", "layout")
        final = asyncio.run(client.board.read())
        assert isinstance(final, LocalBoard) and len(final.rows) == 3
        assert final.rows[:2] == shared.rows
    assert hub_display.all_scene_ids() == before


def test_repaired_remote_failure_reaches_cli_and_mcp(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    placement = LocalPlacement()
    ports = replace(HubComposition.ports(), board_access=placement)
    monkeypatch.setattr(HubComposition, "ports", staticmethod(lambda: ports))
    monkeypatch.setattr(tools, "OPERATIONS", HubComposition.operations())
    placement.current = BoardSeat("ci-triage", "agent:B", "layout")
    local = tools.OPERATIONS.board.store
    remote = RoomBoard(tmp_path / "other-hub" / "room-board.db")
    alice = BoardSeat("ci-triage", "agent:A", "layout")
    failure = remote.append(
        alice, BoardPost(request_id="red", kind="failure", payload={"test": "parser"})
    )
    pair = BoardRepair(endpoint(local, remote), endpoint(remote, local))
    local.coverage.expect("layout", (remote.instance_id(),))
    before = hub_display.all_scene_ids()
    with _running_luxd() as port:
        paths = HubPaths()
        paths.prepare()
        paths.port_path.write_text(str(port))
        assert _cli("read").status == "Disconnected — updates may be missing"
        assert pair.run() == 1
        assert _cli("read").rows == (failure,)
        shared = anyio.run(_mcp, f"http://127.0.0.1:{port}", failure.entry_id)
        assert shared.status == "Connected"
        assert pair.run() == 1
        assert remote.read(alice) == shared.rows
        assert shared.rows[1].author == "agent:B"
        placement.current = BoardSeat("other", "agent:B", "layout")
        assert _cli("read").rows == ()
        assert isinstance(
            asyncio.run(LuxClient.connect().board.read(failure.entry_id)), OpError
        )
    assert hub_display.all_scene_ids() == before
