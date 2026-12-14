"""The Hub reads LUX_OWNED_FRAME_GRACE_SECONDS once, at start, never at import."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from punt_lux.hub.grace_period import GracePeriod

_VARIABLE = GracePeriod.ENVIRONMENT
_HUB = (
    "import sys; from punt_lux.hub.luxd import main; "
    "sys.argv = ['luxd-hub', '--port', '0']; main()"
)


@pytest.fixture
def home() -> Iterator[Path]:
    """A short private HOME, so the Hub's state and log stay out of the real one."""
    path = Path(tempfile.mkdtemp(prefix="lux-grace-", dir="/tmp"))
    yield path
    shutil.rmtree(path)


def _python(
    code: str, home: Path, setting: str, *, log_level: str | None = None
) -> subprocess.CompletedProcess[str]:
    environment = {**os.environ, "HOME": str(home), _VARIABLE: setting}
    if log_level is not None:
        environment["LUX_LOG_LEVEL"] = log_level
    return subprocess.run(
        [sys.executable, "-c", code],
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_importing_the_hub_package_ignores_a_bad_setting(home: Path) -> None:
    result = _python("import punt_lux.hub", home, "soon")

    assert result.returncode == 0, result.stderr


def test_importing_every_hub_module_ignores_a_bad_setting(home: Path) -> None:
    code = (
        "import punt_lux.hub.luxd, punt_lux.hub.hub_lifespan, "
        "punt_lux.hub.hub_store_factory"
    )

    result = _python(code, home, "-1")

    assert result.returncode == 0, result.stderr


def test_a_bad_setting_stops_the_hub_with_the_setting_on_stderr(home: Path) -> None:
    result = _python(_HUB, home, "soon")

    assert result.returncode != 0
    assert _VARIABLE in result.stderr
    assert "'soon'" in result.stderr


@pytest.mark.parametrize("log_level", [None, "CRITICAL"])
def test_a_bad_setting_is_logged_at_critical_even_at_the_strictest_level(
    home: Path, log_level: str | None
) -> None:
    _python(_HUB, home, "soon", log_level=log_level)

    log = (home / ".punt-labs/lux/logs/lux.log").read_text()
    records = [line for line in log.splitlines() if "CRITICAL" in line]
    assert any(_VARIABLE in line and "'soon'" in line for line in records), log
