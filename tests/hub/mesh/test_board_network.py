"""Prove direct board repair between three production Hubs on private TLS ports."""

from __future__ import annotations

import json
from contextlib import ExitStack
from pathlib import Path

import pytest

from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.cross_host_listener import CrossHostListener
from punt_lux.display.display_log import DisplayLog
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.hub.room_board import BoardSeat, RoomBoard
from punt_lux.wire.model.messages.connect_message import MeshDeclaration
from punt_lux.wire.operations.board import BoardPost, BoardRow
from tests.display._mtls_harness import MtlsMaterial
from tests.display.connection.connection_harness import ServedDisplay
from tests.hub.mesh.test_production import Node, _expect_pairs, _port
from tests.pty.restart_rig import Sandbox, wait_until

_ROOM = "ci-triage"
_LAYOUT = "layout"
_READER = BoardSeat(_ROOM, "observer", _LAYOUT)


def _ordered(rows: list[BoardRow]) -> tuple[BoardRow, ...]:
    return tuple(sorted(rows, key=lambda row: (row.time_us, row.entry_id)))


def _expect(boards: list[RoomBoard], rows: list[BoardRow]) -> None:
    expected = _ordered(rows)
    assert wait_until(lambda: all(b.read(_READER) == expected for b in boards), 30), [
        [row.entry_id for row in board.read(_READER)] for board in boards
    ]


def _registration(board: RoomBoard) -> str:
    (consent,) = board.path.parent.glob("consent-*.json")
    declaration = MeshDeclaration.from_dict(json.loads(consent.read_bytes()))
    assert declaration.action == "join" and declaration.layout_id == _LAYOUT
    return declaration.peer.instance_id


@pytest.mark.integration
def test_three_hubs_repair_after_display_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    RoomsFile.at_home().write({"layout_id": _LAYOUT})
    material = MtlsMaterial(tmp_path)
    context = material.ca.trust_anchor().build_ssl_context()
    context.load_cert_chain(*material.write_pair(*material.ca.issue_leaf("localhost")))
    port = _port()
    nodes: list[Node] = []
    boards: list[RoomBoard] = []
    rows: list[BoardRow] = []
    with ExitStack() as homes:
        for name in ("same.example", "same.example", "third.example"):
            box = Sandbox()
            homes.callback(box.remove)
            nodes.append(Node(box, name, material, port))
            boards.append(RoomBoard(box.home / ".punt-labs" / "lux" / "room-board.db"))
        for i, board in enumerate(boards):
            writer = BoardSeat(_ROOM, f"writer-{i}", _LAYOUT)
            post = BoardPost(request_id="seed", kind="failure", payload={"test": i})
            rows.append(board.append(writer, post))
            assert board.read(_READER) == (rows[-1],)
        origins = [row.hub_id for row in rows]
        assert len(set(origins)) == 3
        with ExitStack() as first:
            listener = CrossHostListener(context)
            listener.setup("127.0.0.1", port)
            with ServedDisplay(PeerHandler.standard(DisplayLog()), cross_host=listener):
                for node, board, origin in zip(nodes, boards, origins, strict=True):
                    node.start(first)
                    node.join()
                    assert _registration(board) == origin == board.instance_id()
                _expect_pairs(nodes)
                _expect(boards, rows)

            fix = BoardPost(
                request_id="late-fix",
                kind="proposed_fix",
                parent_id=rows[0].entry_id,
                payload={"patch": "retry parser"},
            )
            writer = BoardSeat(_ROOM, "second-writer", _LAYOUT)
            rows.append(boards[1].append(writer, fix))
            assert rows[-1].hub_id == origins[1]
            _expect(boards, rows)

        # Without a Display, the missed write needs cached introductions.
        offline = BoardPost(request_id="offline", kind="note", payload={"run": 2})
        rows.append(boards[2].append(writer, offline))
        with ExitStack() as restarted:
            for node in nodes:
                node.start(restarted)
            _expect_pairs(nodes)
            assert [_registration(board) for board in boards] == origins
            _expect(boards, rows)
            nodes[0].leave()
            _expect_pairs(nodes[1:])
            private = boards[0].append(writer, offline)
            retained = _ordered([*rows, private])
            # Require successful traffic in both directions before testing isolation.
            for index in (1, 2):
                post = BoardPost(request_id="active", kind="note", payload={"i": index})
                rows.append(boards[index].append(writer, post))
                _expect(boards[1:], rows)
            assert boards[0].read(_READER) == retained
