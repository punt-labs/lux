"""Withdraw through the private CLI while board storage is busy."""

from __future__ import annotations

import asyncio
from threading import Event
from typing import TYPE_CHECKING

from typer.testing import CliRunner

from punt_lux.cli.__main__ import app
from punt_lux.hub.board_coverage import BoardRoster
from punt_lux.hub.mesh.roster_file import RosterFile
from punt_lux.hub.mesh.roster_handoff import RosterHandoff
from punt_lux.hub.room_board import RoomBoard
from punt_lux.wire.mesh.roster import MeshPeer, MeshRoster
from tests.hub.mesh.test_consent_recovery import (
    _enable,
    control_socket as control_socket,
    offline_admin as offline_admin,
    withdrawals as withdrawals,
)
from tests.hub.mesh.test_mesh_admin import _ask

if TYPE_CHECKING:
    from pathlib import Path
    from threading import Timer

    import pytest

    from punt_lux.hub.mesh.mesh_admin import MeshAdmin


def test_cli_warns_before_database_unlocks(
    control_socket: Path,
    offline_admin: MeshAdmin,
    withdrawals: list[Timer],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    board = RoomBoard(control_socket.parent / "board.db")
    ready, clearing, cleared = Event(), Event(), Event()
    expect = BoardRoster.expect

    def record(roster: BoardRoster, layout: str, peers: tuple[str, ...]) -> None:
        if not peers:
            clearing.set()
        expect(roster, layout, peers)
        (ready if peers else cleared).set()

    def denied(file: RosterFile, value: object) -> None:
        raise OSError("cannot save withdrawal")

    monkeypatch.setattr(BoardRoster, "expect", record)

    async def exercise() -> None:
        async with offline_admin.running():
            assert await asyncio.to_thread(ready.wait, 3)
            with board.connection() as db, monkeypatch.context() as fault:
                db.execute("BEGIN IMMEDIATE")
                fault.setattr(RosterFile, "replace", denied)
                result = await asyncio.to_thread(
                    CliRunner().invoke, app, ["hub", "mesh", "off"]
                )
                assert result.exit_code == 1
                assert "restart may restore" in result.stderr
                assert "coverage" in result.stderr
                assert clearing.is_set() and not cleared.is_set()
                assert "restart may restore" in await _ask(control_socket, "status")
            assert await asyncio.to_thread(cleared.wait, 3)
            withdrawals[0].interval = 0
            withdrawals[0].run()
            assert board.coverage.report("blue").status == "local-only"

    asyncio.run(exercise())


def test_slow_failure_retries_after_cli_returns(
    control_socket: Path, offline_admin: MeshAdmin, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready, entered, release, retried = Event(), Event(), Event(), Event()
    expect = BoardRoster.expect

    def fail_once(roster: BoardRoster, layout: str, peers: tuple[str, ...]) -> None:
        if not peers and not entered.is_set():
            entered.set()
            assert release.wait(8)
            raise OSError("database locked")
        expect(roster, layout, peers)
        (ready if peers else retried).set()

    monkeypatch.setattr(BoardRoster, "expect", fail_once)

    async def exercise() -> None:
        async with offline_admin.running():
            try:
                assert await asyncio.to_thread(ready.wait, 3)
                for _ in range(2):
                    response = await _ask(control_socket, "off")
                    assert response.startswith("Warning: Room sharing off.")
                    assert "coverage" in response
                    assert entered.is_set() and not retried.is_set()
            finally:
                release.set()
            assert await asyncio.to_thread(retried.wait, 3)
            board = RoomBoard(control_socket.parent / "board.db")
            assert board.coverage.report("blue").status == "local-only"

    asyncio.run(exercise())


def test_shutdown_joins_slow_cleanup(
    control_socket: Path, offline_admin: MeshAdmin, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready, entered, release, finished = Event(), Event(), Event(), Event()
    expect = BoardRoster.expect

    def hold(roster: BoardRoster, layout: str, peers: tuple[str, ...]) -> None:
        if not peers:
            entered.set()
            assert release.wait(8)
        expect(roster, layout, peers)
        (ready if peers else finished).set()

    monkeypatch.setattr(BoardRoster, "expect", hold)

    async def exercise() -> None:
        before = asyncio.all_tasks()
        try:
            async with offline_admin.running():
                assert await asyncio.to_thread(ready.wait, 3)
                response = await asyncio.wait_for(_ask(control_socket, "off"), 3)
                assert "coverage" in response
                assert entered.is_set() and not finished.is_set()
                asyncio.get_running_loop().call_soon(release.set)
            assert finished.is_set()
            assert not asyncio.all_tasks() - before
        finally:
            release.set()

    asyncio.run(exercise())


def test_rejoin_supersedes_clear_waiting_for_an_earlier_write(
    control_socket: Path, offline_admin: MeshAdmin, monkeypatch: pytest.MonkeyPatch
) -> None:
    handoff = RosterHandoff(control_socket.parent, "display")
    entered, resume, replaced = Event(), Event(), Event()
    writes: list[tuple[str, ...]] = []
    expect = BoardRoster.expect

    def block(roster: BoardRoster, layout: str, peers: tuple[str, ...]) -> None:
        if not entered.is_set():
            entered.set()
            assert resume.wait(10)
        expect(roster, layout, peers)
        writes.append(peers)
        if len(writes) > 1:
            replaced.set()

    monkeypatch.setattr(BoardRoster, "expect", block)

    async def exercise() -> None:
        async with offline_admin.running():
            try:
                assert await asyncio.to_thread(entered.wait, 3)
                response = await asyncio.wait_for(_ask(control_socket, "off"), 3)
                assert "coverage" in response
                await _enable(control_socket, 8555)
                choice = handoff.choice
                assert choice and choice.action == "join"
                new = MeshPeer("c" * 32, "new.example", "127.0.0.1", 8556)
                roster = MeshRoster("blue", 2, (choice.peer, new))
                handoff.accept(choice, roster, lambda: True)
            finally:
                resume.set()
            assert await asyncio.to_thread(replaced.wait, 3)
        assert writes == [("b" * 32,), ("c" * 32,)]

    asyncio.run(exercise())
