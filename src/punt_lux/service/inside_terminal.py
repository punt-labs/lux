"""Whether this process runs in a shell the terminal daemon started."""

from __future__ import annotations

import os
from pathlib import Path
from typing import ClassVar, final


@final
class InsideTerminal:
    """A restart that ends programs would end such a shell halfway."""

    # The names the daemon exports; ``pty.daemon_exchange`` defines the same.
    MARKER: ClassVar[str] = "LUX_IN_TERMINAL"
    SOCKET: ClassVar[str] = "LUX_PTY_SOCKET"

    @classmethod
    def require_outside(cls, socket: Path) -> None:
        """Accept a shell that restarting the daemon on ``socket`` will not end.

        Raises:
            RuntimeError: This shell belongs to that daemon.
        """
        held = os.environ.get(cls.SOCKET)
        is_its_socket = bool(held) and Path(held or "").resolve() == socket.resolve()
        if os.environ.get(cls.MARKER) or is_its_socket:
            raise RuntimeError(
                "This would end the terminal you are typing in. Run it from a "
                "terminal outside Lux. Your programs are still running."
            )
