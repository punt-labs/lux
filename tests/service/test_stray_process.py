"""A stray same-named process never changes a restart check's verdict.

A demo stack runs the real ``luxd-hub`` binary, so ``pgrep -x`` lists it beside
the operator's Hub. Each restart check must name the service's process by the
service's own pid record, however the pids order.
"""

from __future__ import annotations

import os
import socket
import subprocess
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import MagicMock, patch

import pytest

from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.service import DISPLAY_SPEC, HUB_SPEC
from punt_lux.service._display_pid_record import DisplayPidRecord
from punt_lux.service._display_restart_attempt import ReadinessError, RestartAttempt
from punt_lux.service._display_restart_scope import DisplayRestartScope
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.service.display_restart import DisplayRestart, DisplayRestartError
from punt_lux.service.hub_restart import HubRestart, HubRestartError
from punt_service import PortConflictError, ServiceActionFailedError, ServiceProcess
from punt_service._port_guard import PortGuard

# pid 1 is alive and below every other pid: the stray that sorts first.
_STRAY = 1
_OLD = os.getpid()
_NEW = os.getppid()


def _pgrep(*pids: int) -> CompletedProcess[bytes]:
    return CompletedProcess("pgrep", 0, stdout="".join(f"{p}\n" for p in pids).encode())


def _processes(lsof: CompletedProcess[str]) -> Callable[..., object]:
    """Answer ``lsof`` with its holder and ``pgrep`` with the stray and real Hub."""

    def run(argv: list[str], **_kwargs: object) -> object:
        return lsof if argv[0] == "lsof" else _pgrep(_STRAY, _OLD)

    return run


def _listing(current: list[CompletedProcess[bytes]]) -> Callable[..., object]:
    """Answer every ``pgrep`` with whatever ``current`` holds at that moment."""

    def run(*_args: object, **_kwargs: object) -> CompletedProcess[bytes]:
        return current[0]

    return run


def test_hub_restart_watches_the_pid_file_not_the_lowest_pid(tmp_path: Path) -> None:
    paths = HubPaths(tmp_path)
    paths.pid_path.write_text(str(_OLD))
    paths.port_path.write_text("8430")
    listing = [_pgrep(_STRAY, _OLD)]
    manager = MagicMock()

    def respawn() -> str:
        paths.pid_path.write_text(str(_NEW))
        listing[0] = _pgrep(_STRAY, _NEW)
        return "restarted"

    manager.restart.side_effect = respawn
    with (
        patch("punt_lux.service.hub_restart._POLL_SECONDS", 0.001),
        patch("punt_lux.service.hub_restart._WAIT_SECONDS", 0.5),
        patch(
            "punt_service._backends.subprocess.run",
            side_effect=_listing(listing),
        ),
    ):
        line = HubRestart(manager=manager, paths=paths).run()
    assert f"pid {_NEW}" in line


@pytest.fixture
def display_socket() -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="lux-s-") as directory:
        path = Path(directory) / "d.sock"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(str(path))
            server.listen(4)
            yield path


def test_display_attempt_captures_the_socket_owner_not_the_lowest_pid(
    display_socket: Path,
) -> None:
    process = ServiceProcess(
        DISPLAY_SPEC.process_name, DisplayPidRecord(DisplayPaths(display_socket))
    )
    with patch(
        "punt_service._backends.subprocess.run",
        return_value=_pgrep(_STRAY, _OLD),
    ):
        attempt = RestartAttempt.start(DISPLAY_SPEC, process, 30)
    assert attempt.before == _OLD


def test_port_guard_calls_the_hubs_own_port_ours_despite_a_stray(
    tmp_path: Path,
) -> None:
    paths = HubPaths(tmp_path)
    paths.pid_path.write_text(str(_OLD))
    guard = PortGuard(HUB_SPEC, paths.pid_file)
    lsof = CompletedProcess("lsof", 0, stdout=f"{_OLD}\n")
    with patch("punt_service._port_guard.subprocess.run", side_effect=_processes(lsof)):
        result = guard.check()
    assert (result.status, result.pid) == ("ours", _OLD)


def test_port_guard_still_flags_a_stray_holding_the_port(tmp_path: Path) -> None:
    paths = HubPaths(tmp_path)
    paths.pid_path.write_text(str(_OLD))
    guard = PortGuard(HUB_SPEC, paths.pid_file)
    lsof = CompletedProcess("lsof", 0, stdout=f"{_STRAY}\n")
    with patch("punt_service._port_guard.subprocess.run", side_effect=_processes(lsof)):
        result = guard.check()
    assert (result.status, result.pid) == ("foreign", _STRAY)


def test_a_recorded_pid_no_process_of_that_name_holds_is_absent(
    tmp_path: Path,
) -> None:
    paths = HubPaths(tmp_path)
    paths.pid_path.write_text(str(_OLD))  # stale: reused by an unrelated process
    with patch("punt_service._backends.subprocess.run", return_value=_pgrep(_STRAY)):
        assert ServiceProcess(HUB_SPEC.process_name, paths.pid_file).pid() is None


def test_no_pid_record_means_absent_even_when_a_process_has_the_name(
    tmp_path: Path,
) -> None:
    process = ServiceProcess(HUB_SPEC.process_name, HubPaths(tmp_path).pid_file)
    with patch("punt_service._backends.subprocess.run", return_value=_pgrep(_STRAY)):
        assert process.pid() is None
    assert process.last_observation.holders == {_STRAY}


def test_lookup_timeout_propagates(tmp_path: Path) -> None:
    paths = HubPaths(tmp_path)
    paths.pid_path.write_text(str(_OLD))
    with (
        patch(
            "punt_service._backends.subprocess.run",
            side_effect=subprocess.TimeoutExpired("pgrep", 2),
        ),
        pytest.raises(subprocess.TimeoutExpired),
    ):
        ServiceProcess(HUB_SPEC.process_name, paths.pid_file).pid()


def _hold_port(holder: int) -> Callable[..., object]:
    """Answer ``lsof`` with ``holder`` and ``pgrep`` with the stray and real Hub."""
    return _processes(CompletedProcess("lsof", 0, stdout=f"{holder}\n"))


@pytest.mark.parametrize("stale", [None, 999_999])
def test_port_guard_names_the_pid_file_when_the_record_does_not_match(
    tmp_path: Path, stale: int | None
) -> None:
    paths = HubPaths(tmp_path)
    if stale is not None:
        paths.pid_path.write_text(str(stale))
    guard = PortGuard(HUB_SPEC, paths.pid_file)
    with patch("punt_service._port_guard.subprocess.run", side_effect=_hold_port(_OLD)):
        result = guard.check()
        with pytest.raises(PortConflictError) as raised:
            guard.guard()
    recorded = "no usable pid" if stale is None else f"pid {stale}"
    assert result.status == "unknown"
    assert str(paths.pid_path) in str(raised.value)
    assert f"records {recorded}" in str(raised.value)
    assert f"pid {_OLD} holds the port" in str(raised.value)


def test_corrupt_pid_file_is_logged_not_dropped(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    paths = HubPaths(tmp_path)
    paths.pid_path.write_text("not-a-pid")
    assert paths.pid_file.recorded_pid() is None
    assert str(paths.pid_path) in caplog.text
    assert caplog.records[-1].levelname == "WARNING"


def test_display_scope_says_when_the_display_runs_but_nothing_owns_the_socket(
    tmp_path: Path,
) -> None:
    socket_path = tmp_path / "d.sock"
    paths = DisplayPaths(socket_path)
    process = ServiceProcess(DISPLAY_SPEC.process_name, DisplayPidRecord(paths))
    attempt = RestartAttempt(DISPLAY_SPEC, None, 0, 30, process)
    scope = DisplayRestartScope(attempt, paths)
    with patch("punt_service._backends.subprocess.run", return_value=_pgrep(_STRAY)):
        assert scope.pid((None, False)) is None
    with pytest.raises(ReadinessError) as raised:
        scope.timeout(stabilizing=False)
    assert (
        f"{DISPLAY_SPEC.process_name} running (pids {_STRAY}) "
        f"but no process owns {socket_path}"
    ) in str(raised.value)


def test_hub_restart_timeout_reports_the_last_observation(tmp_path: Path) -> None:
    paths = HubPaths(tmp_path)
    paths.pid_path.write_text(str(_OLD))
    with (
        patch("punt_lux.service.hub_restart._POLL_SECONDS", 0.001),
        patch("punt_lux.service.hub_restart._WAIT_SECONDS", 0.05),
        patch(
            "punt_service._backends.subprocess.run",
            return_value=_pgrep(_STRAY, _OLD),
        ),
        pytest.raises(HubRestartError) as raised,
    ):
        HubRestart(manager=MagicMock(), paths=paths).run()
    message = str(raised.value)
    assert f"was pid {_OLD}" in message
    assert f"{paths.pid_path} records pid {_OLD}" in message
    assert f"running as pid: {_STRAY}, {_OLD}" in message


def test_display_restart_hands_its_one_process_to_the_attempt(tmp_path: Path) -> None:
    restart = DisplayRestart(
        manager=MagicMock(), paths=DisplayPaths(tmp_path / "d.sock")
    )
    with patch.object(
        RestartAttempt, "start", side_effect=ServiceActionFailedError("stop")
    ) as start:
        for _ in range(2):
            with pytest.raises(DisplayRestartError, match="stop"):
                restart.run()
    first, second = (call.args[1] for call in start.call_args_list)
    assert first is second
