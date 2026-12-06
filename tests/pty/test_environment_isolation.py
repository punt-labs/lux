"""Daemon tests leave the terminal markers out of the environment for later tests."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.daemon_exchange import (
    SOCKET_ENVIRONMENT,
    TERMINAL_MARKER_ENVIRONMENT,
)
from punt_lux.pty.environment import user_environment
from punt_lux.pty.server import PtyServer


def test_a_daemon_started_under_a_guarded_environment_leaves_no_markers() -> None:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(SOCKET_ENVIRONMENT, "")
        patch.setenv(TERMINAL_MARKER_ENVIRONMENT, "")
        with tempfile.TemporaryDirectory(prefix="lxenv-", dir="/tmp") as directory:
            server = PtyServer(Path(directory) / "pty.sock", idle_timeout=1)
            server.close()
            assert os.environ[TERMINAL_MARKER_ENVIRONMENT] == "1"
    assert not os.environ.get(TERMINAL_MARKER_ENVIRONMENT)
    assert not os.environ.get(SOCKET_ENVIRONMENT)


def test_tests_in_this_package_start_without_the_markers() -> None:
    assert not os.environ.get(TERMINAL_MARKER_ENVIRONMENT)
    assert not os.environ.get(SOCKET_ENVIRONMENT)


def test_terminal_shells_inherit_the_marker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(TERMINAL_MARKER_ENVIRONMENT, "1")
    assert user_environment()[TERMINAL_MARKER_ENVIRONMENT] == "1"


def test_a_terminal_id_inherited_from_the_daemons_environment_is_not_passed_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LUX_TERM_SESSION", "t-another-terminal")
    assert "LUX_TERM_SESSION" not in user_environment()


def test_an_explicit_session_id_still_reaches_the_shell(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LUX_TERM_SESSION", "t-another-terminal")
    env = user_environment({"LUX_TERM_SESSION": "t-own"})
    assert env["LUX_TERM_SESSION"] == "t-own"
