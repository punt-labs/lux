"""Set the running daemon's ``ps``/``top``/Activity Monitor name."""

from __future__ import annotations

# Only the daemons import this. On macOS, importing setproctitle checks the process
# into LaunchServices and each rename is broadcast to every AppKit app, so a client
# library that imported it would make every dependent tool's test workers rename
# themselves at the Display.
from setproctitle import setproctitle


def set_process_title(name: str) -> None:
    """Set this process's title."""
    setproctitle(name)
