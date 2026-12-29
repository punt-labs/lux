"""The ``lux-files`` command."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import signal
import subprocess
import sys
from collections.abc import Generator
from pathlib import Path
from typing import NoReturn

from punt_lux.client.facade import LuxClient
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.kernel.logging_config import process_diagnostics
from punt_lux.wire.operations.common import OpError

from .files_daemon import FilesDaemon
from .files_service import FilesService

__all__: list[str] = []


_VERBS = {
    "run": "serve the menu entries in the foreground",
    "install": "start now and at login, and turn Files back on",
    "uninstall": "stop, remove the menu entries and frames, and stay off",
    "restart": "take the installed build if Files is running",
    "status": "say whether Files is running and how many repositories it knows",
}


def main() -> None:
    """Run the Files daemon, ask it to open a path, or manage its service."""
    parser = argparse.ArgumentParser(
        prog="lux-files", description="Browse enabled repositories in Lux."
    )
    verbs = parser.add_subparsers(
        dest="verb", required=True, metavar=f"{{{','.join(_VERBS)}}}"
    )
    for name, about in _VERBS.items():
        verbs.add_parser(name, help=about)
    opening = verbs.add_parser("open", help="show a folder or file in Files")
    opening.add_argument("path")
    # For installers: install, unless you uninstalled Files. No help line.
    verbs.add_parser("upgrade").add_argument("--within", type=int, default=0)
    chosen = parser.parse_args()
    verb: str = chosen.verb
    if verb == "run":
        with process_diagnostics("daemon", "lux-files"):
            daemon = FilesDaemon(LuxHome.resolve())
            with contextlib.suppress(KeyboardInterrupt):
                asyncio.run(daemon.serve())
        return
    with process_diagnostics("cli", "lux-files"):
        if verb == "open":
            _open(chosen.path)
            return
        _manage(verb, getattr(chosen, "within", 0))


def _open(asked: str) -> None:
    """Ask Files, through the Hub, to show ``asked``."""
    try:
        full = str(Path(asked).expanduser().absolute())
        result = asyncio.run(LuxClient.connect().files.open(full))
    except (OSError, RuntimeError) as error:
        sys.stderr.write(f"{error}\n")
        raise SystemExit(1) from error
    if isinstance(result, OpError):
        sys.stderr.write(f"{result.reason}\n")
        raise SystemExit(1)
    sys.stdout.write(f"{result.told()}\n")


@contextlib.contextmanager
def _answering_within(seconds: int) -> Generator[None]:
    """Give up on a service manager that never answers; 0 waits for ever."""

    def give_up(*_: object) -> None:
        msg = f"the service manager did not answer within {seconds} seconds."
        raise TimeoutError(msg)

    previous = signal.signal(signal.SIGALRM, give_up)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def _manage(verb: str, within: int) -> None:
    service = FilesService(LuxHome.resolve())
    actions = {
        "install": service.install,
        "upgrade": service.upgrade,
        "uninstall": service.uninstall,
        "restart": service.restart,
        "status": service.status,
    }
    try:
        with _answering_within(within):
            said = actions[verb]()
    except subprocess.CalledProcessError as error:
        # The command is ``systemctl --user <step> ...``.
        reason = (
            f"systemctl would not {error.cmd[2]} it. "
            "Run `systemctl --user status lux-files` to see why."
        )
        _fail(verb, reason, error)
    except (OSError, RuntimeError) as error:
        _fail(verb, str(error), error)
    else:
        sys.stdout.write(f"{said}\n")


def _fail(verb: str, reason: str, cause: Exception) -> NoReturn:
    if verb in ("install", "upgrade"):
        reason = f"lux-files could not be installed: {reason}"
    if verb == "install":
        reason = f"{reason}\nThen run `lux-files install` again."
    sys.stderr.write(f"{reason}\n")
    raise SystemExit(1) from cause


if __name__ == "__main__":
    main()
