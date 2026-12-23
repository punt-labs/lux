"""Start a rig daemon with a shell, report its pids, then die by SIGKILL.

A test run that is killed (a cancelled job, a timeout) runs no teardown. This
program is such a run: whatever it started must end with it.
"""

from __future__ import annotations

import json
import os
import signal
import sys

from tests.pty.restart_rig import DaemonProcess, Sandbox


def main() -> None:
    """Print ``{"home": ..., "pids": [...]}`` for the daemon family, then die."""
    box = Sandbox()
    daemon = DaemonProcess(box, hostname=None, label="orphan")
    daemon.open_terminal()
    pids = [daemon.pid, *daemon.shell_pids(), *daemon.helper_pids()]
    sys.stdout.write(json.dumps({"home": str(box.home), "pids": pids}) + "\n")
    sys.stdout.flush()
    os.kill(os.getpid(), signal.SIGKILL)


if __name__ == "__main__":
    main()
