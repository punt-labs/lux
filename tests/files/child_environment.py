"""The environment a test gives a child process."""

from __future__ import annotations

import os

__all__ = ["child_environment"]

# The last three keep a child off this machine's own Display and runtime files.
_NEEDED = ("HOME", "PATH", "TMPDIR", "XDG_RUNTIME_DIR", "LUX_SOCKET")


def child_environment(**overrides: str) -> dict[str, str]:
    """Return the variables a child needs, and ``overrides``.

    Nothing else is passed on: a failing test prints what it was given, and the
    developer's own variables hold credentials.
    """
    kept = {name: os.environ[name] for name in _NEEDED if name in os.environ}
    return kept | overrides
