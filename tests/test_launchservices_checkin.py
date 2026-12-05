"""Importing the client package never checks a process into macOS LaunchServices.

``setproctitle`` registers its process with LaunchServices on import, and each
rename is then broadcast to every AppKit application, the Display included. A tool
that depends on the client (vox, quarry) and runs under pytest-xdist would rename
its workers on every test. The dependency scan in ``test_client_dependencies.py``
proves the package no longer asks for it; this proves the process is not registered.
"""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(
    platform.system() != "Darwin" or shutil.which("lsappinfo") is None,
    reason="LaunchServices and lsappinfo exist only on macOS",
)

# One fresh interpreter: import, then ask LaunchServices whether this pid is known.
_PROBE = """
import os, subprocess, sys
for module in sys.argv[1:]:
    __import__(module)
listing = subprocess.run(
    ["lsappinfo", "list"], capture_output=True, text=True, check=False
).stdout
pid = os.getpid()
print("registered" if f"pid = {pid} " in listing or f"pid = {pid}\\n" in listing
      else "unregistered")
"""

_CLIENT_PACKAGES = (
    "punt_lux.client",
    "punt_lux.kernel",
    "punt_lux.wire",
    "punt_lux.applets",
)


def _registration(*modules: str) -> str:
    done = subprocess.run(
        [sys.executable, "-I", "-c", _PROBE, *modules],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    return done.stdout.strip()


def test_importing_setproctitle_registers_the_process_so_the_probe_sees_it() -> None:
    if _registration("setproctitle") != "registered":
        pytest.skip("this session's LaunchServices does not register setproctitle")


def test_importing_the_client_packages_does_not_register_the_process() -> None:
    if _registration("setproctitle") != "registered":
        pytest.skip("this session's LaunchServices does not register setproctitle")
    assert _registration(*_CLIENT_PACKAGES) == "unregistered"
