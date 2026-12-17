"""Error messages name what was seen: the port's own reason, the dead pid, no pid."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.kernel.pid_file import PidFile
from punt_lux.service import DISPLAY_SPEC
from punt_lux.service._display_pid_record import DisplayPidRecord
from punt_lux.service._display_restart_attempt import ReadinessError, RestartAttempt
from punt_lux.service._display_restart_scope import DisplayRestartScope
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.service.hub_restart import HubRestart, HubRestartError
from punt_service import ServiceProcess
from punt_service._binary_sweep import BinarySweepReport
from punt_service._doctor_result import DoctorResult
from punt_service._legacy_sweep import LegacySweepReport
from punt_service._port_guard import PortGuardResult


def test_doctor_prints_the_port_results_own_reason() -> None:
    reason = "pid 7 holds the port and is running as luxd-hub, but no record"
    result = DoctorResult(
        display_name="luxd-hub",
        process_name="luxd-hub",
        health_port=8430,
        legacy=LegacySweepReport(outcomes=()),
        binary=BinarySweepReport(outcomes=()),
        port=PortGuardResult(status="unknown", pid=None, reason=reason),
        repair_failed=False,
    )
    rendered = result.render()
    assert f"could not verify ({reason})" in rendered
    assert "lsof not found" not in rendered


def _next_listing(listings: Iterator[set[int]]) -> Callable[[str], frozenset[int]]:
    """Answer each process-name lookup with the next scripted listing."""

    def lookup(_name: str) -> frozenset[int]:
        return frozenset(next(listings))

    return lookup


def test_display_pending_reason_forgets_a_pid_that_has_died(tmp_path: Path) -> None:
    paths = DisplayPaths(tmp_path / "d.sock")
    process = ServiceProcess(DISPLAY_SPEC.process_name, DisplayPidRecord(paths))
    scope = DisplayRestartScope(
        RestartAttempt(DISPLAY_SPEC, None, 0, 30, process), paths
    )
    listings = iter([{4242}, set()])
    with patch(
        "punt_service._service_process.pgrep_pids",
        side_effect=_next_listing(listings),
    ):
        assert scope.pid((None, False)) is None
        assert scope.pid((None, False)) is None
    with pytest.raises(ReadinessError) as raised:
        scope.timeout(stabilizing=False)
    assert "4242" not in str(raised.value)


def test_hub_timeout_says_not_running_when_no_hub_was_up(tmp_path: Path) -> None:
    paths = HubPaths(tmp_path)
    with (
        patch("punt_lux.service.hub_restart._POLL_SECONDS", 0.001),
        patch("punt_lux.service.hub_restart._WAIT_SECONDS", 0.05),
        patch("punt_service._service_process.pgrep_pids", return_value=frozenset()),
        pytest.raises(HubRestartError) as raised,
    ):
        HubRestart(manager=MagicMock(), paths=paths).run()
    assert "was not running" in str(raised.value)
    assert "was pid None" not in str(raised.value)


def test_an_empty_pid_file_is_quiet_like_a_missing_one(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "hub.pid"
    path.write_text("")  # luxd truncates, then writes, during start
    with caplog.at_level(logging.WARNING):
        assert PidFile(path).recorded_pid() is None
    assert caplog.records == []


def test_a_garbled_pid_file_is_still_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "hub.pid"
    path.write_text("not-a-pid")
    with caplog.at_level(logging.WARNING):
        assert PidFile(path).recorded_pid() is None
    assert str(path) in caplog.text
