"""The ``daemon`` fixture yields a daemon that is already listening."""

from __future__ import annotations

import socket
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration


def test_the_daemon_accepts_a_connection_the_moment_the_fixture_yields(
    daemon: Path,
) -> None:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        probe.settimeout(2)
        probe.connect(str(daemon))
