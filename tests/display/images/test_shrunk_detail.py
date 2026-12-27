"""A picture drawn much smaller keeps its one-pixel lines, on a real GL window."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.e2e, pytest.mark.gui]

_PROBE = Path(__file__).with_name("shrink_probe.py")


def test_every_one_pixel_line_shows_when_the_picture_is_shrunk() -> None:
    xvfb_run = shutil.which("xvfb-run")
    if xvfb_run is None:
        msg = "xvfb-run is required to open the probe window"
        raise RuntimeError(msg)
    done = subprocess.run(
        [xvfb_run, "-a", sys.executable, str(_PROBE)],
        capture_output=True,
        text=True,
        timeout=90,
        check=True,
    )

    lines = json.loads(done.stdout.splitlines()[-1])

    assert min(lines) > 20, lines
