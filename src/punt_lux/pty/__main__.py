"""Foreground entry point for the terminal-session daemon."""

from __future__ import annotations

import argparse
import signal
from importlib import import_module
from types import FrameType

from punt_lux.kernel.logging_config import record_signal
from punt_lux.pty.entry_runtime import DaemonOptions, TerminalRuntime
from punt_lux.pty.stop_signals import StopSignals


class PtyEntryPoint:
    """Run the independent owner; Display disconnect never reaches this lifecycle."""

    @staticmethod
    @TerminalRuntime.run("daemon", "terminal daemon")
    def main() -> None:
        parser = argparse.ArgumentParser(description="Lux local terminal-session owner")
        options = DaemonOptions.parse(parser)
        # The socket is claimed as soon as the application is built, and a client
        # can stop the daemon from then on. The signals stay pending until the
        # handlers exist, so none meets the default action and leaves the socket.
        with StopSignals.held():
            try:
                module = import_module("punt_lux.pty.application")
                server = module.PtyApplication(options.socket, menu=options.menu)
            except (ModuleNotFoundError, OSError) as error:
                TerminalRuntime.start_failed(parser, error)

            def stop(number: int, _frame: FrameType | None) -> None:
                record_signal(number)
                server.stop()

            signal.signal(signal.SIGTERM, stop)
            signal.signal(signal.SIGINT, stop)
        server.run()


if __name__ == "__main__":
    PtyEntryPoint.main()
