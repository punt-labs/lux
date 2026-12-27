"""set_process_title really renames the process; a missing setproctitle is fatal."""

from __future__ import annotations

import subprocess
import sys

import pytest


def test_importing_daemon_modules_does_not_start_native_title_services() -> None:
    code = """
import sys
import punt_lux.hub.luxd
import punt_lux.display.luxd_display
print('loaded' if 'setproctitle' in sys.modules else 'deferred')
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", code],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    assert result.stdout.strip() == "deferred"


def test_set_process_title_changes_the_process_title() -> None:
    code = """
from punt_lux.service.proctitle import set_process_title
set_process_title('lux-proctitle-test')
from setproctitle import getproctitle
print(getproctitle())
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", code],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert result.stdout.strip() == "lux-proctitle-test"


@pytest.mark.parametrize(
    "module",
    [
        "punt_lux.service.proctitle",
        "punt_lux.hub.luxd",
        "punt_lux.display.luxd_display",
    ],
)
def test_import_fails_when_setproctitle_is_missing(module: str):
    # setproctitle is a required base dependency, so its absence is a broken
    # install. Blocking the import in a fresh interpreter must make every module
    # that names the process raise at import, not leave a silent no-op behind
    # (`lux hub restart` and `lux display restart` confirm a recorded pid is still
    # held by a process of those names).
    code = f"import sys; sys.modules['setproctitle'] = None; import {module}"
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode != 0
    last_line = result.stderr.strip().splitlines()[-1]
    assert last_line.startswith("ModuleNotFoundError: import of setproctitle halted"), (
        result.stderr
    )
