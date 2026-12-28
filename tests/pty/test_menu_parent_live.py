"""Menu helper detects actual owner death without a PID-reuse liveness guess."""

from __future__ import annotations

import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration


# The helper's command line, before and after it names itself.
_SHOWN = ("punt_lux.pty.menu_entry", "luxd-pty-menu")


def test_menu_helper_exits_if_owner_dies_before_or_after_helper_start() -> None:
    with tempfile.TemporaryDirectory(prefix="lxparent-", dir="/tmp") as directory:
        env = {
            **os.environ,
            "HOME": directory,
            "LUX_LOG_LEVEL": "INFO",
            "LUX_PTY_SOCKET": str(Path(directory) / "pty.sock"),
        }
        ps = shutil.which("ps")
        assert ps is not None
        code = (
            "import os,sys,time; "
            "pid=os.posix_spawn(sys.executable,[sys.executable,'-m',"
            "'punt_lux.pty.menu_entry',str(os.getpid())],"
            "dict(os.environ)); "
            "print(pid,flush=True); time.sleep(30)"
        )
        owner = subprocess.Popen(
            [sys.executable, "-c", code],
            env=env,
            stdout=subprocess.PIPE,
        )
        helper: int | None = None
        try:
            assert owner.stdout is not None
            assert select.select([owner.stdout], [], [], 3)[0]
            helper = int(owner.stdout.readline())
            owner.kill()
            owner.wait(timeout=3)
            # The owner may die before Python has imported the helper. Prove
            # it actually started, then time its response, not cold imports.
            log = Path(directory) / ".punt-labs/lux/logs/lux.log"
            started = f"terminal menu helper started (pid={helper},"
            startup = time.monotonic() + 30
            while not log.exists() or started not in log.read_text():
                assert time.monotonic() < startup, "menu helper did not start"
                time.sleep(0.05)
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                result = subprocess.run(
                    [ps, "-ww", "-o", "command=", "-p", str(helper)],
                    capture_output=True,
                    text=True,
                    timeout=2,
                    check=False,
                )
                if not any(name in result.stdout for name in _SHOWN):
                    break
                time.sleep(0.05)
            else:
                pytest.fail("menu helper remained after its actual owner died")
            diagnostics = log.read_text()
            assert f"parent pid={owner.pid} is gone" in diagnostics, diagnostics
            assert "terminal menu helper exiting: normal return" in diagnostics
            assert not (Path(directory) / ".punt-labs/lux/hub.port").exists()
        finally:
            if owner.poll() is None:
                owner.kill()
                owner.wait(timeout=3)
            if helper is not None:
                result = subprocess.run(
                    [ps, "-ww", "-o", "command=", "-p", str(helper)],
                    capture_output=True,
                    text=True,
                    timeout=2,
                    check=False,
                )
                if any(name in result.stdout for name in _SHOWN):
                    os.kill(helper, signal.SIGKILL)
            if owner.stdout is not None:
                owner.stdout.close()
