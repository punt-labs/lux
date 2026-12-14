"""Foreground entry point for the terminal-session daemon."""

from __future__ import annotations

import argparse
from importlib import import_module

from punt_lux.pty.entry_runtime import DaemonOptions, TerminalRuntime
from punt_lux.pty.stop_signals import StopRelay, StopSignals


class PtyEntryPoint:
    """Run the independent owner; Display disconnect never reaches this lifecycle."""

    @staticmethod
    @TerminalRuntime.run("daemon", "terminal daemon")
    def main() -> None:
        parser = argparse.ArgumentParser(description="Lux local terminal-session owner")
        options = DaemonOptions.parse(parser)
        # The socket is claimed as soon as the application is built, and a client
        # can stop the daemon from then on. The signals stay pending until the
        # relay is installed, so none meets the default action and leaves the
        # socket, and one that arrives during a failed start cannot change its status.
        relay = StopRelay()
        with StopSignals.held():
            relay.install()
            try:
                module = import_module("punt_lux.pty.application")
                server = module.PtyApplication(options.socket, menu=options.menu)
            except (ModuleNotFoundError, OSError) as error:
                TerminalRuntime.start_failed(parser, error)
            relay.attach(server)
        server.run()


if __name__ == "__main__":
    PtyEntryPoint.main()
