"""Hub (luxd) path resolution and liveness, symmetric to DisplayPaths.

Locates luxd's state directory and PID/port files, and
reports hub liveness from its PID file, and from its health answer when another
Hub may have published there. The display-process counterpart
lives in ``service/display_paths.py``.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
from contextlib import suppress
from pathlib import Path
from typing import Self, final

from punt_lux.kernel.home_paths import LuxHome
from punt_lux.kernel.pid_file import PidFile

logger = logging.getLogger(__name__)
_PORT_FILE = "hub.port"
_PID_FILE = "hub.pid"
_PROBE_TIMEOUT_S = 2.0
_PROBE_BYTES = 1024


@final
class HubPaths:
    """Resolve luxd state paths and report hub liveness from its PID file.

    All paths derive from a single ``_dir`` root — the mirror of DisplayPaths'
    socket root for the luxd process rather than the display process.
    """

    _dir: Path
    __slots__ = ("_dir",)

    def __new__(cls, root: Path | None = None) -> Self:
        """Resolve metadata paths under the specified or default Hub root."""
        self = super().__new__(cls)
        self._dir = root or LuxHome.resolve().root
        return self

    @property
    def dir(self) -> Path:
        """Return the hub state directory, usually ``~/.punt-labs/lux/``."""
        return self._dir

    @property
    def pid_path(self) -> Path:
        """Return the PID file path for luxd."""
        return self._dir / _PID_FILE

    @property
    def port_path(self) -> Path:
        """Return the port file path for luxd."""
        return self._dir / _PORT_FILE

    def prepare(self) -> None:
        """Secure the Hub state directory before publishing runtime files."""
        self._dir = LuxHome(self._dir).prepare_root()

    # None return = port file absent/unwritten — genuine absence contract (PY-TS-14).
    def read_port(self) -> int | None:
        """Read the hub port from the port file, or None if not available."""
        try:
            with suppress(FileNotFoundError):
                return int(self.port_path.read_text().strip())
        except (ValueError, OSError):
            logger.warning("Could not read Hub port file")
        return None

    @property
    def pid_file(self) -> PidFile:
        """Return luxd's PID file, the record of which process is the Hub."""
        return PidFile(self.pid_path)

    def another_hub_serves(self, own_port: int) -> bool:
        """Say whether another running Hub has published its port here.

        The system reuses pids, so a live one proves nothing by itself: the
        published port must also answer as a Hub. A port the caller holds itself
        was left by a Hub that is gone.
        """
        port = self.read_port()
        if port is None or port == own_port or not self.is_running():
            return False
        return self._answers_as_hub(port)

    @staticmethod
    def _answers_as_hub(port: int) -> bool:
        connection = http.client.HTTPConnection(
            "127.0.0.1", port, timeout=_PROBE_TIMEOUT_S
        )
        try:
            connection.request("GET", "/health")
            body = json.loads(connection.getresponse().read(_PROBE_BYTES))
        # OverflowError: the file held a number that is no port.
        except (OSError, OverflowError, ValueError, http.client.HTTPException) as error:
            logger.info("Published Hub port %d does not answer: %s", port, error)
            return False
        finally:
            connection.close()
        return isinstance(body, dict) and body.keys() >= {"status", "sessions"}

    def is_running(self) -> bool:
        """Return whether luxd is running, per its PID file."""
        pid = self.pid_file.recorded_pid()
        if pid is None:
            return False
        try:
            with suppress(PermissionError):
                os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True
