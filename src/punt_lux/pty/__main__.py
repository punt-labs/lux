"""Foreground entry point for the terminal-session daemon."""

from __future__ import annotations

import argparse
import os
import sys
from importlib import import_module

from punt_lux.pty.entry_runtime import DaemonOptions, TerminalRuntime
from punt_lux.pty.handover_record import HandoverRecord
from punt_lux.pty.process_title import ForkSafeTitle
from punt_lux.pty.rehearsal import Rehearsal
from punt_lux.pty.stop_signals import StopRelay, StopSignals
from punt_lux.service.handover_files import OwnerNote


class PtyEntryPoint:
    """Run the independent owner; Display disconnect never reaches this lifecycle."""

    @staticmethod
    @TerminalRuntime.run("daemon", "terminal daemon")
    def main() -> None:
        parser = argparse.ArgumentParser(description="Lux local terminal-session owner")
        options = DaemonOptions.parse(parser)
        if options.rehearse >= 0:
            PtyEntryPoint._rehearse(options.rehearse)
            return
        ForkSafeTitle.show("luxd-pty")
        # The socket is claimed as soon as the application is built, and a client
        # can stop the daemon from then on. The signals stay pending until the
        # relay is installed, so none meets the default action and leaves the
        # socket, and one that arrives during a failed start cannot change its status.
        relay = StopRelay()
        with StopSignals.held():
            relay.install()
            try:
                module = import_module("punt_lux.pty.application")
                server = module.PtyApplication(
                    options.socket, menu=options.menu, record=options.adopt
                )
            except (ModuleNotFoundError, OSError) as error:
                TerminalRuntime.start_failed(parser, error)
            relay.attach(server, server.handover.ask)
            # Written once a hand-over signal has a handler, never before.
            note = OwnerNote(os.getpid(), HandoverRecord.FORMAT)
            note.write()
        if options.adopt >= 0:
            StopSignals.release()
        try:
            server.run()
        finally:
            note.withdraw()

    @staticmethod
    def _rehearse(record: int) -> None:
        """Try the record; say in one sentence why this build cannot take it."""
        module = import_module("punt_lux.pty.application")
        try:
            module.PtyApplication.rehearse(record)
        except (ValueError, RuntimeError) as error:
            sys.stderr.write(f"{Rehearsal.SAYS}{error}\n")
            raise SystemExit(1) from error


if __name__ == "__main__":
    PtyEntryPoint.main()
