"""Set the running daemon's ``ps``/``top``/Activity Monitor name."""

from __future__ import annotations

from importlib import import_module
from importlib.util import find_spec

# Fail at import on a broken install, but do not start macOS LaunchServices
# threads just because a caller imported a daemon's application factory.
if find_spec("setproctitle") is None:
    import_module("setproctitle")  # raise the original import error


def set_process_title(name: str) -> None:
    """Set this process's title."""
    import_module("setproctitle").setproctitle(name)
