"""Run a luxd-pty whose launcher table comes from the test that started it."""

from __future__ import annotations

import argparse
import faulthandler
import signal
from functools import partial
from pathlib import Path
from types import FrameType
from unittest.mock import patch

from punt_lux.pty.core import SessionCore
from punt_lux.pty.server import PtyServer
from tests.pty.launchers import TestLaunchers
from tests.pty.private_account import require_private_account


class LauncherDaemon:
    """Foreground entry point mirroring ``python -m punt_lux.pty --no-menu``."""

    @staticmethod
    def main() -> None:
        require_private_account()
        parser = argparse.ArgumentParser()
        parser.add_argument("--socket", type=Path, required=True)
        # Process creation is the one boundary a test replaces: sessions start
        # the programs the test listed instead of the user's login shell.
        core = partial(SessionCore, TestLaunchers.from_environment())
        with patch("punt_lux.pty.server.SessionCore", core):
            server = PtyServer(parser.parse_args().socket.absolute(), idle_timeout=30)

        def stop(_number: int, _frame: FrameType | None) -> None:
            server.stop()

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        # A daemon that outlives SIGTERM is asked for its stacks before it is killed,
        # so the test failure names the call it is stuck in.
        faulthandler.register(signal.SIGUSR1, all_threads=True)
        # The socket file exists from bind(), before listen() and before the
        # handlers above; only this line says the daemon can be dialled and stopped.
        print("ready", flush=True)
        server.run()


if __name__ == "__main__":
    LauncherDaemon.main()
