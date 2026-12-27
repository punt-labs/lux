"""Restart the optional machine-local terminal daemon for `make restart`."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from punt_lux.kernel.home_paths import LuxHome
from punt_lux.kernel.logging_config import configure_logging
from punt_lux.kernel.socket_owner import SocketOwner
from punt_lux.service.inside_terminal import InsideTerminal
from punt_lux.service.terminal_service import TerminalService
from punt_service import ServiceActionFailedError, ServiceNotInstalledError

_STOPPED = "The Hub and Display were not restarted."


def _aim_at(supervised_socket: Path) -> None:
    """Make the restart act on the supervised daemon, whatever this shell says.

    A shell may name another socket for its own Display. One that names the
    supervised socket, however spelled, keeps naming it: that marks a shell
    this daemon started.
    """
    held = os.environ.pop(InsideTerminal.SOCKET, "")
    if held and _same_node(Path(held), supervised_socket):
        os.environ[InsideTerminal.SOCKET] = str(supervised_socket)


def _same_node(first: Path, second: Path) -> bool:
    """Tell whether two spellings name one filesystem node.

    Compares device and inode, so symlinks, ``..``, doubled slashes and case
    folding all resolve. When either node is missing, compares resolved paths.
    """
    try:
        a, b = first.stat(), second.stat()
    except OSError:
        return first.resolve() == second.resolve()
    return (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)


def main() -> int:
    """Restart a running PTY service without starting it on inactive machines."""
    configure_logging("lux", "cli")
    # The supervisor starts luxd-pty without overriding its default socket.
    path = LuxHome.resolve().pty_socket
    _aim_at(path)
    service = TerminalService()
    if not service.is_active:
        # A daemon started by hand keeps the old build, so the Displays that
        # restart after this one would talk to it.
        if (stray := SocketOwner(path).pid()) is not None:
            print(
                f"{_STOPPED}\nluxd-pty is not supervised but answers on its socket "
                f"(pid {stray}); stop it, then run make restart again.",
                file=sys.stderr,
            )
            return 1
        print("luxd-pty is not running; skipping restart.")
        return 0
    try:
        said = service.restart()
    except (RuntimeError, ServiceActionFailedError, ServiceNotInstalledError) as error:
        # The reason goes last: it is what the reader has to act on.
        print(f"{_STOPPED}\n{error}", file=sys.stderr)
        return 1
    print(said)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
