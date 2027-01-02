"""Run the installed probes with a real Display and an isolated Hub observer."""

from __future__ import annotations

import json
import socket
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from punt_lux.hub import hub, hub_clients, hub_display, luxd
from punt_lux.hub.inbox import inbox_depth_for
from punt_lux.hub.replicator_instance import hub_callback_menus, hub_menu_registry
from punt_lux.operations.client_listing import ClientListing
from punt_lux.wire.operations.menu_results import MenuList
from tests.placed_terminal import ORIGIN, terminal_window
from tools.demo_stack.driver import StackDriver
from tools.demo_stack.launcher import StackLauncher
from tools.demo_stack.state import StackState
from tools.demo_stack.stopper import StackStopper


def _observe(listener: socket.socket) -> None:
    """Report the test Hub's state to the harness, never to an MCP client."""
    clients = ClientListing(hub_display, hub_clients, hub, inbox_depth_for)
    while True:
        peer, _ = listener.accept()
        with peer:
            menus = MenuList(
                menus=[
                    *hub_menu_registry.menu_bar(),
                    *hub_callback_menus.callback_menus(),
                ]
            )
            snapshot = {
                "roster": clients.read().model_dump(mode="json"),
                "menus": menus.model_dump(mode="json"),
            }
            peer.sendall(json.dumps(snapshot, ensure_ascii=False).encode())


def run_hub() -> None:
    """Let the demo Display place the terminal alongside its own CLI window."""
    state = StackState(Path.cwd())
    if not state.is_demo_root() or state.home != Path.home():
        raise ValueError("expected the private demo stack")
    # This in-process daemon has no renewal loop. Cover the 25-minute CI job.
    with (
        terminal_window(lease_ttl=1800, title="Terminal"),
        socket.socket(socket.AF_UNIX) as listener,
    ):
        listener.bind(str(state.run_dir / "observer.sock"))
        listener.listen()
        Thread(target=_observe, args=(listener,), daemon=True).start()
        luxd.main()


if __name__ == "__main__":
    # The demo launcher runs luxd-hub via runpy from its own private cwd.
    with TemporaryDirectory() as directory:
        bin_dir = Path(directory)
        for name in ("lux", "luxd-display"):
            (bin_dir / name).symlink_to(Path(sys.executable).parent / name)
        (bin_dir / "luxd-hub").write_text(
            f"import sys\nsys.path.insert(0, {str(Path.cwd())!r})\n"
            "from tests.opencode_terminal import run_hub\nrun_hub()\n"
        )
        path = Path(sys.argv[1])
        driver = StackDriver(StackLauncher(path, bin_dir).start(), bin_dir)
        # The demo launcher waits for its own CLI window. The terminal can
        # arrive in the next Display update. Require both in the same Room.
        try:
            deadline = time.monotonic() + 15
            while not any(
                scene["local_id"] == f"terminal-{ORIGIN.session}"
                for scene in json.loads(driver.scenes())["scenes"]
            ):
                if time.monotonic() >= deadline:
                    raise TimeoutError("Display did not place the test terminal")
                time.sleep(0.1)
        except BaseException:
            StackStopper(path).stop()
            raise
