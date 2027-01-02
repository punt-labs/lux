"""Two real Hub processes receive terminal placements from a private Display."""

from __future__ import annotations

from contextlib import ExitStack
from typing import TYPE_CHECKING

import httpx
import pytest

from punt_lux.display.connection.arrivals import SceneArrived
from punt_lux.display.connection.outbound import Interaction
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.cross_host_listener import CrossHostListener
from punt_lux.display.display_log import DisplayLog
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations.room_status import RoomStatus
from tests.display._mtls_harness import MtlsMaterial
from tests.display.connection.connection_harness import ServedDisplay
from tests.hub.mesh.test_production import Node, _port
from tests.pty.restart_rig import DaemonProcess, Sandbox, wait_until

if TYPE_CHECKING:
    from pathlib import Path

LAYOUT = "1" * 32
BLUE = "2" * 32
GOLD = "3" * 32


class Writer:
    """Control a real terminal showing through Display IPC and read it through REST."""

    def __init__(
        self,
        stack: ExitStack,
        box: Sandbox,
        host: str,
        screen: ServedDisplay[PeerHandler],
    ) -> None:
        daemon = DaemonProcess(box, hostname=host, label="writer")
        stack.callback(daemon.reap)
        stack.callback(daemon.stop)
        self.session = daemon.open_terminal()
        self.screen = screen
        self.serial = 0
        self.arrival: SceneArrived
        assert wait_until(self.arrived, 20), [
            log.read_text()[-1600:]
            for log in (
                box.log_for("hub"),
                box.log_for("daemon-writer"),
                box.home / ".punt-labs/lux/logs/lux.log",
            )
            if log.exists()
        ]
        port = (box.home / ".punt-labs/lux/hub.port").read_text().strip()
        self.client = stack.enter_context(
            httpx.Client(
                base_url=f"http://127.0.0.1:{port}",
                trust_env=False,
                headers={
                    "X-Lux-Client-Name": "private-" + host,
                    TerminalOrigin.HEADER: self.session,
                },
            )
        )

    def arrived(self) -> bool:
        for arrival in self.screen.thread.inbox.drain():
            if isinstance(arrival, SceneArrived) and arrival.scene.id.endswith(
                "terminal-" + self.session
            ):
                self.arrival = arrival
                return True
        return False

    def move(self, room: str) -> None:
        self.serial += 1
        scene = self.arrival.scene
        decision = RoomPlacement(
            generation=scene.frame_generation,
            layout_id=LAYOUT,
            room=room,
            serial=self.serial,
            minimized=not room,
            user_placed=True,
        )
        event = decision.event(scene.frame_id, scene.id, self.arrival.hub.wire_token)
        self.screen.thread.outbox.post(Interaction(self.serial, event.hub_token, event))
        assert wait_until(lambda: self.status().room_id == (room or None), 10)

    def status(self) -> RoomStatus:
        response = self.client.get("/room")
        response.raise_for_status()
        return RoomStatus.model_validate_json(response.content)


@pytest.mark.integration
def test_live_hubs_publish_terminal_moves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    RoomsFile.at_home().write({"layout_id": LAYOUT})
    material = MtlsMaterial(tmp_path)
    context = material.ca.trust_anchor().build_ssl_context()
    context.load_cert_chain(*material.write_pair(*material.ca.issue_leaf("localhost")))
    port = _port()
    listener = CrossHostListener(context)
    listener.setup("127.0.0.1", port)
    with ExitStack() as stack:
        screen = stack.enter_context(
            ServedDisplay(PeerHandler.standard(DisplayLog()), cross_host=listener)
        )

        def start(host: str) -> tuple[Node, Sandbox]:
            box = Sandbox()
            stack.callback(box.remove)
            node = Node(box, host, material, port)
            node.start(stack)
            node.join(LAYOUT)
            return node, box

        left, first = start("a.example")
        right, second = start("b.example")
        left.expect(1)
        right.expect(1)
        a = Writer(stack, first, "a.example", screen)
        b = Writer(stack, second, "b.example", screen)
        a.move(BLUE)
        b.move(BLUE)
        assert wait_until(lambda: bool(b.status().remote and a.status().remote), 10)
        (peer,) = b.status().remote
        assert a.session not in b.status().model_dump_json()
        assert "private-a" not in b.status().model_dump_json()
        listing = b.client.get("/frames", timeout=15)
        listing.raise_for_status()
        assert listing.json()["coverage"] == "complete", listing.text
        assert "pty.sock" not in listing.text
        (remote,) = [
            frame["frame_id"]
            for frame in listing.json()["frames"]
            if frame["frame_id"].startswith("peer-")
        ]
        inspected = b.client.get(f"/frames/{remote}", timeout=15)
        inspected.raise_for_status()
        assert inspected.json()["frame_id"] == remote
        assert a.session not in inspected.text
        a.move(GOLD)
        assert wait_until(lambda: not b.status().remote, 10)
        assert b.client.get(f"/frames/{remote}", timeout=15).status_code == 404
        b.move(GOLD)
        assert wait_until(lambda: b.status().remote == (peer,), 10)
        a.move("")
        assert wait_until(lambda: not b.status().remote, 10)
        assert not a.status().remote
        a.move(GOLD)
        assert wait_until(lambda: b.status().remote == (peer,), 10)
        left.leave()
        assert wait_until(lambda: not b.status().remote, 10)
        assert b.status().room_id == GOLD
        assert a.client.get("/frames").json()["coverage"] == "local"
        assert a.client.get("/board").json()["status"] == "local-only"
