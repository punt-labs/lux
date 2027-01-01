"""Recover private Room controls while the Hub and Display stay connected."""

from __future__ import annotations

import asyncio
import os
import tempfile
from threading import Event
from typing import TYPE_CHECKING

import pytest
from typer.testing import CliRunner

from punt_lux.cli.__main__ import app
from punt_lux.hub.board_coverage import BoardRoster
from punt_lux.hub.board_sync import BoardSync
from punt_lux.hub.mesh.dispatch import MeshDispatch
from punt_lux.hub.mesh.link import MeshCredentials, Peer, RoomMesh
from punt_lux.hub.mesh.mesh_admin import MeshAdmin
from punt_lux.hub.mesh.mesh_control import MeshControl
from punt_lux.hub.mesh.roster_file import RosterFile
from punt_lux.hub.mesh.roster_handoff import RosterHandoff
from punt_lux.hub.mesh.roster_intent import RosterIntent
from punt_lux.hub.room_board import RoomBoard
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.mesh.roster import MeshPeer, MeshRoster
from tests.hub.mesh.test_mesh_admin import _ask

if TYPE_CHECKING:
    from pathlib import Path
    from threading import Timer

    from punt_lux.hub.mesh.roster_handoff import RosterSession
    from punt_lux.wire.model.messages.connect_message import MeshDeclaration


@pytest.fixture
def control_socket(monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", tempfile.mkdtemp(prefix="lux-"))
    monkeypatch.delenv("LUX_HOME", raising=False)
    return HubPaths().dir / f"mesh-{os.getpid()}.sock"


async def _enable(path: Path, port: int = 8444) -> None:
    response = await _ask(path, "on", layout="blue", host="127.0.0.1", port=port)
    assert response.startswith("Room sharing on for blue;")


def _introduce(handoff: RosterHandoff, revision: int) -> None:
    choice = handoff.choice
    assert choice and choice.action == "join"
    remote = MeshPeer("b" * 32, "remote.example", "127.0.0.1", 8445)
    roster = MeshRoster("blue", revision, (choice.peer, remote))
    handoff.accept(choice, roster, lambda: True)


@pytest.fixture
def offline_admin(control_socket: Path, monkeypatch: pytest.MonkeyPatch) -> MeshAdmin:
    async def offline(mesh: RoomMesh, peer: Peer | None = None) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(RoomMesh, "_listen", offline)
    monkeypatch.setattr(RoomMesh, "_dial", offline)
    root = control_socket.parent
    paths = HubPaths()
    paths.prepare()
    paths.pid_path.write_text(str(os.getpid()))
    control = MeshControl(root, "display")
    control.execute(
        {"action": "on", "layout": "blue", "host": "127.0.0.1", "port": 8444}
    )
    _introduce(control.handoff, 1)
    ca = root / "ca"
    ca.write_bytes(b"offline")
    dispatch = MeshDispatch(board=BoardSync(RoomBoard(root / "board.db")))
    return MeshAdmin(
        "display",
        lambda session: session.close(),
        MeshCredentials(ca, ca, ca),
        dispatch,
    )


@pytest.fixture
def withdrawals(monkeypatch: pytest.MonkeyPatch) -> list[Timer]:
    timers: list[Timer] = []

    def capture(timer: Timer) -> None:
        timers.append(timer)

    monkeypatch.setattr("punt_lux.hub.mesh.roster_intent.Timer.start", capture)
    monkeypatch.setattr(RosterIntent, "_blocked", {})
    monkeypatch.setattr(RosterIntent, "_pending", {})
    monkeypatch.setattr(RosterIntent, "_warnings", {})
    return timers


def test_withdrawal_is_saved_before_waiting_for_board_workers(
    control_socket: Path, offline_admin: MeshAdmin, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready = asyncio.Event()
    observed: list[tuple[bool, str]] = []
    close = RoomMesh.close

    async def listen(mesh: RoomMesh) -> None:
        ready.set()
        await asyncio.Event().wait()

    async def drain(mesh: RoomMesh) -> None:
        choice = RosterHandoff(control_socket.parent, "display").choice
        assert choice is not None
        observed.append((mesh._closed, choice.action))
        await close(mesh)

    monkeypatch.setattr(RoomMesh, "_listen", listen)
    monkeypatch.setattr(RoomMesh, "close", drain)

    async def exercise() -> None:
        async with offline_admin.running():
            await asyncio.wait_for(ready.wait(), 5)
            await _ask(control_socket, "off")

    asyncio.run(exercise())
    assert observed == [(True, "withdraw")]


def test_off_waits_for_original_identity(
    control_socket: Path,
    offline_admin: MeshAdmin,
    withdrawals: list[Timer],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = control_socket.parent
    identity = root / "hub-instance-id"
    handoff = RosterHandoff(root, "display")
    original = handoff.choice
    assert original is not None
    ready = Event()
    expect = BoardRoster.expect

    def record(roster: BoardRoster, layout: str, peers: tuple[str, ...]) -> None:
        expect(roster, layout, peers)
        if peers:
            ready.set()

    monkeypatch.setattr(BoardRoster, "expect", record)

    async def exercise() -> None:
        async with offline_admin.running():
            assert await asyncio.to_thread(ready.wait, 3)
            saved = identity.rename(root / "original")
            response = await _ask(control_socket, "off")
            assert "restart may restore" in response
            assert not identity.exists()
            report = RoomBoard(root / "board.db").coverage.report("blue")
            assert report.status == "local-only"
            assert handoff.choice is None
            saved.rename(identity)
            withdrawals[0].interval = 0
            withdrawals[0].run()
            status = await _ask(control_socket, "status")
            assert status.startswith("Room sharing off.")

    asyncio.run(exercise())
    assert next(root.glob("withdraw-*.json")).is_file()
    restored = RosterHandoff(root, "display").choice
    assert restored and restored.action == "withdraw"
    assert restored.peer == original.peer
    assert restored.generation == original.generation + 1


@pytest.mark.parametrize("rejoin", [False, True])
def test_cli_off_preserves_warning_when_coverage_fails(
    control_socket: Path,
    offline_admin: MeshAdmin,
    withdrawals: list[Timer],
    monkeypatch: pytest.MonkeyPatch,
    rejoin: bool,
) -> None:
    root = control_socket.parent
    handoff = RosterHandoff(root, "display")
    ready, available, cleared, retried = Event(), Event(), Event(), Event()
    expect = BoardRoster.expect
    attempts: list[str] = []

    def record(roster: BoardRoster, layout: str, peers: tuple[str, ...]) -> None:
        if not peers and not available.is_set():
            attempts.append(layout)
            if len(attempts) > 1:
                retried.set()
            raise OSError("coverage unavailable")
        expect(roster, layout, peers)
        (ready if peers else cleared).set()

    def denied(file: RosterFile, value: object) -> None:
        raise OSError("withdrawal unavailable")

    monkeypatch.setattr(BoardRoster, "expect", record)

    async def exercise() -> None:
        async with offline_admin.running():
            assert await asyncio.to_thread(ready.wait, 3)
            ready.clear()
            with monkeypatch.context() as fault:
                fault.setattr(RosterFile, "replace", denied)
                result = await asyncio.to_thread(
                    CliRunner().invoke, app, ["hub", "mesh", "off"]
                )
                assert result.exit_code == 1
                assert "restart may restore" in result.stderr
                assert "coverage" in result.stderr
                assert await asyncio.to_thread(retried.wait, 3)
                assert "restart may restore" in await _ask(control_socket, "status")
                if not rejoin:
                    available.set()
                    assert await asyncio.to_thread(cleared.wait, 4)
                    assert "restart may restore" in await _ask(control_socket, "status")
            if rejoin:
                await _enable(control_socket, 8555)
                _introduce(handoff, 2)
                assert await asyncio.to_thread(ready.wait, 4)
                available.set()
            withdrawals[0].interval = 0
            withdrawals[0].run()
            state = "on for blue" if rejoin else "off"
            status = await _ask(control_socket, "status")
            assert status.startswith(f"Room sharing {state}")

    asyncio.run(exercise())
    report = RoomBoard(root / "board.db").coverage.report("blue")
    assert bool(report.peers) == rejoin
    assert cleared.is_set() != rejoin


@pytest.mark.parametrize("rejoin", [False, True])
def test_unreadable_consent(
    control_socket: Path,
    monkeypatch: pytest.MonkeyPatch,
    rejoin: bool,
    withdrawals: list[Timer],
) -> None:
    async def exercise() -> None:
        path = control_socket
        handoff = RosterHandoff(path.parent, "display")
        loop = asyncio.get_running_loop()
        notices: asyncio.Queue[str] = asyncio.Queue()

        def announce(session: RosterSession) -> None:
            loop.call_soon_threadsafe(notices.put_nowait, session.declaration.action)
            session.close()

        admin = MeshAdmin("display", announce, None, MeshDispatch())
        async with admin.running():
            await _enable(path)
            assert await asyncio.wait_for(notices.get(), 3) == "join"

            def denied(_file: RosterFile) -> object:
                raise PermissionError("private storage unavailable")

            with monkeypatch.context() as fault:
                fault.setattr(RosterFile, "read", denied)
                for command in ("off", "status"):
                    response = await _ask(path, command)
                    assert response.startswith("Warning: Room sharing off.")
                    assert "restart may restore" in response
                    assert "Retrying automatically" in response
                assert handoff.choice is None
            assert withdrawals
            if rejoin:
                await _enable(path, 8555)
                withdrawals[0].run()  # A late retry cannot reverse the newer join.
            else:
                withdrawals[0].run()
                assert await asyncio.wait_for(notices.get(), 4) == "withdraw"
            expected = "on for blue" if rejoin else "off"
            assert (await _ask(path, "status")).startswith(f"Room sharing {expected}")
        restored = RosterHandoff(path.parent, "display").choice
        assert restored is not None
        assert restored.action == ("join" if rejoin else "withdraw")
        assert restored.generation > 1
        if rejoin:
            assert restored.peer.port == 8555
        else:
            assert next(path.parent.glob("withdraw-*.json")).is_file()

    asyncio.run(exercise())


def test_cli_withdrawal_retries_independently_of_a_stalled_display(
    control_socket: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered, resume = Event(), Event()
    timers: list[Timer] = []

    def announce(session: RosterSession) -> None:
        if session.declaration.action == "join":
            entered.set()
            assert resume.wait(8)
        session.close()

    def denied(_file: RosterFile) -> object:
        raise PermissionError("temporarily inaccessible")

    async def exercise() -> None:
        admin = MeshAdmin("display", announce, None, MeshDispatch())
        HubPaths().pid_path.write_text(str(os.getpid()))
        async with admin.running():
            try:
                await _enable(control_socket)
                assert await asyncio.to_thread(entered.wait, 3)
                with monkeypatch.context() as fault:
                    fault.setattr(RosterFile, "read", denied)
                    fault.setattr(
                        "punt_lux.hub.mesh.roster_intent.Timer.start", capture
                    )
                    result = await asyncio.to_thread(
                        CliRunner().invoke, app, ["hub", "mesh", "off"]
                    )
                    assert result.exit_code == 1
                    assert "restart may restore" in result.stderr
                    assert len(timers) == 1
                    for delay in (1, 2, 4, 8, 16, 30, 30):
                        assert timers[-1].interval == delay
                        timers[-1].interval = 0
                        timers[-1].run()
                timers[-1].interval = 0
                timers[-1].run()
                assert (await _ask(control_socket, "status")).startswith(
                    "Room sharing off."
                )
                assert next(control_socket.parent.glob("withdraw-*.json")).is_file()
            finally:
                resume.set()

    def capture(timer: Timer) -> None:
        timers.append(timer)

    monkeypatch.setattr(RosterIntent, "_pending", {})
    asyncio.run(exercise())


def test_off_fences_an_announcement_already_reading_consent(
    control_socket: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    initial = RosterHandoff.declaration
    entered, resume = Event(), Event()

    def delayed(
        owner: RosterHandoff, instance: str, hostname: str
    ) -> MeshDeclaration | None:
        choice = initial(owner, instance, hostname)
        if choice and choice.action == "join":
            entered.set()
            assert resume.wait(5)
        return choice

    monkeypatch.setattr(RosterHandoff, "declaration", delayed)

    async def exercise() -> None:
        loop = asyncio.get_running_loop()
        sent: asyncio.Queue[str] = asyncio.Queue()

        def announce(session: RosterSession) -> None:
            loop.call_soon_threadsafe(sent.put_nowait, session.declaration.action)
            session.close()

        admin = MeshAdmin("display", announce, None, MeshDispatch())
        async with admin.running():
            try:
                await _enable(control_socket)
                assert await asyncio.to_thread(entered.wait, 3)
                assert await _ask(control_socket, "off") == "Room sharing off."
            finally:
                resume.set()
            assert await asyncio.wait_for(sent.get(), 3) == "withdraw"

    asyncio.run(exercise())
