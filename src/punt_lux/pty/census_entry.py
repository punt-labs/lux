"""Print one terminal census and exit, in a process of its own.

``lux terminal status`` runs this, so an install whose terminal engine does not
load still answers, and the command line never imports the daemon's code.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from punt_lux.client.facade import LuxClient
from punt_lux.pty.daemon_exchange import DaemonExchange
from punt_lux.pty.terminal_census import TerminalCensus


class CensusEntryPoint:
    """Ask the daemon on the socket named by the one argument, and the Hub."""

    @staticmethod
    def main() -> None:
        census = TerminalCensus(
            DaemonExchange(Path(sys.argv[1])),
            lambda: asyncio.run(LuxClient.connect(timeout=2.0).scene.ls()),
        )
        sys.stdout.write(f"{census.sentence()}\n")


if __name__ == "__main__":
    CensusEntryPoint.main()
