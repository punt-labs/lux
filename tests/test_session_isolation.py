"""The test session never reaches the user's own Lux home.

Lux writes its durable log under ``Path.home() / ".punt-labs" / "lux"``. Any
code that resolves that home during the suite must land in the session's
private root; otherwise the suite writes into the operator's real ``lux.log``
and its fake displays read as real ones there.
"""

from __future__ import annotations

import pwd
from os import getuid
from pathlib import Path

import pytest
from punt_observe._private_fs import PrivatePaths


def _account_home() -> Path:
    return Path(pwd.getpwuid(getuid()).pw_dir)


def test_home_is_the_session_private_root(private_tmpdir: Path) -> None:
    assert Path.home() != _account_home()
    assert Path.home().is_relative_to(private_tmpdir)


def test_lux_log_root_is_inside_the_private_home(private_tmpdir: Path) -> None:
    assert PrivatePaths.root("lux").is_relative_to(private_tmpdir)


@pytest.mark.e2e
def test_end_to_end_tests_keep_the_real_home() -> None:
    """Services installed by an e2e test run under the real HOME, so it must too."""
    assert Path.home() == _account_home()
