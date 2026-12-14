"""Wait for a daemon subprocess to say it can be dialled and stopped."""

from __future__ import annotations

import contextlib
import subprocess
import time
from pathlib import Path
from typing import Self

READY_LINE = "ready\n"


class DaemonLogs:
    """A daemon's stdout and stderr, in files so a full pipe can never stall it.

    The daemon prints ``ready`` once it listens; its socket file proves nothing,
    because ``bind()`` creates the file before ``listen()``.
    """

    _out: Path
    _err: Path

    def __new__(cls, directory: Path) -> Self:
        self = super().__new__(cls)
        self._out, self._err = directory / "daemon.out", directory / "daemon.err"
        return self

    @property
    def out_path(self) -> Path:
        return self._out

    @property
    def err_path(self) -> Path:
        return self._err

    @staticmethod
    def signal_masks(pid: int) -> str:
        """The signal lines of ``/proc/<pid>/status``: blocked, ignored, caught."""
        try:
            lines = Path(f"/proc/{pid}/status").read_text().splitlines()
        except OSError as error:
            return f"no /proc status ({error})"
        return ", ".join(
            line.replace("\t", " ") for line in lines if line.startswith("Sig")
        )

    @property
    def stdout(self) -> str:
        return self._out.read_text("utf-8", "replace")

    @property
    def stderr(self) -> str:
        return self._err.read_text("utf-8", "replace")

    def wait_ready(
        self, process: subprocess.Popen[bytes], timeout_s: float = 10
    ) -> None:
        """Return once ``process`` printed its ready line.

        Raises:
            AssertionError: The line did not come in time; the message says whether
                the daemon is dead or hung, what it printed, and its stderr.
        """
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self.stdout.startswith(READY_LINE):
                return
            if process.poll() is not None:
                break
            time.sleep(0.01)
        status = process.poll()
        state = "hung" if status is None else f"exited with {status}"
        if status is None:
            process.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=5)  # still unkillable: report the hang anyway
        raise AssertionError(
            f"daemon {state} during startup; first line {self.stdout!r}; "
            f"its stderr:\n{self.stderr}"
        )
