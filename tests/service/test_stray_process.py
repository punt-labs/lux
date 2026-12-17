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
from punt_lux.service._display_restart_attempt import RestartAttempt
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.service.hub_restart import HubRestart
from punt_service._port_guard import PortGuard
from punt_service._service_process import ServiceProcess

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
    guard = PortGuard(HUB_SPEC, paths)
    lsof = CompletedProcess("lsof", 0, stdout=f"{_OLD}\n")
    with patch("punt_service._port_guard.subprocess.run", side_effect=_processes(lsof)):
        result = guard.check()
    assert (result.status, result.pid) == ("ours", _OLD)


def test_port_guard_still_flags_a_stray_holding_the_port(tmp_path: Path) -> None:
    paths = HubPaths(tmp_path)
    paths.pid_path.write_text(str(_OLD))
    guard = PortGuard(HUB_SPEC, paths)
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
        assert ServiceProcess(HUB_SPEC.process_name, paths).pid() is None


def test_no_pid_record_means_absent_without_a_process_lookup(tmp_path: Path) -> None:
    with patch("punt_service._backends.subprocess.run") as run:
        assert ServiceProcess(HUB_SPEC.process_name, HubPaths(tmp_path)).pid() is None
    run.assert_not_called()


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
        ServiceProcess(HUB_SPEC.process_name, paths).pid()
