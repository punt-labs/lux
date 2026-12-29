"""CLI-adapter tests for ``lux hub`` -- the admin process-supervision group."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from punt_lux.cli.__main__ import app
from punt_lux.service import HubServiceManager
from punt_service._port_guard import PortGuard
from tests.service._fake_launchd import FakeLaunchd

runner = CliRunner()


class TestHubStatus:
    def test_status_reports_not_running_with_no_pid_file(self) -> None:
        with patch("punt_lux.kernel.hub_paths.HubPaths.is_running", return_value=False):
            result = runner.invoke(app, ["hub", "status"])
        assert result.exit_code == 1
        assert "not running" in result.output


class TestHubStart:
    def test_start_resumes_a_stopped_installed_service(self) -> None:
        with (
            patch("punt_lux.kernel.hub_paths.HubPaths.is_running", return_value=False),
            patch("punt_lux.cli.hub.HubServiceManager") as mock_cls,
        ):
            mock_cls.return_value.start.return_value = "luxd started."
            result = runner.invoke(app, ["hub", "start"])
        assert result.exit_code == 0
        assert "luxd started." in result.output
        mock_cls.return_value.start.assert_called_once()

    def test_start_reports_not_installed(self) -> None:
        from punt_service import ServiceNotInstalledError

        with (
            patch("punt_lux.kernel.hub_paths.HubPaths.is_running", return_value=False),
            patch("punt_lux.cli.hub.HubServiceManager") as mock_cls,
        ):
            mock_cls.return_value.start.side_effect = ServiceNotInstalledError(
                "luxd is not installed. Run 'lux hub install' first."
            )
            result = runner.invoke(app, ["hub", "start"])
        assert result.exit_code == 1
        assert "lux hub install" in result.output

    def test_start_reports_already_running_without_calling_the_backend(self) -> None:
        with (
            patch("punt_lux.kernel.hub_paths.HubPaths.is_running", return_value=True),
            patch("punt_lux.kernel.hub_paths.HubPaths.read_port", return_value=8430),
            patch("punt_lux.cli.hub.HubServiceManager") as mock_cls,
        ):
            result = runner.invoke(app, ["hub", "start"])
        assert result.exit_code == 0
        assert "8430" in result.output
        mock_cls.return_value.start.assert_not_called()

    def test_start_reports_a_failed_supervisor_call_not_success(self) -> None:
        """Regression: the supervisor rejecting the start used to be silently
        reported as "luxd started." (Bugbot HIGH)."""
        from punt_service import ServiceActionFailedError

        with (
            patch("punt_lux.kernel.hub_paths.HubPaths.is_running", return_value=False),
            patch("punt_lux.cli.hub.HubServiceManager") as mock_cls,
        ):
            mock_cls.return_value.start.side_effect = ServiceActionFailedError(
                "luxd start failed. See ~/.punt-labs/lux/logs/lux.log for details."
            )
            result = runner.invoke(app, ["hub", "start"])
        assert result.exit_code == 1
        assert "luxd start failed" in result.output
        assert "luxd started." not in result.output


class TestHubStop:
    def test_stop_calls_the_service_manager(self) -> None:
        with patch("punt_lux.cli.hub.HubServiceManager") as mock_cls:
            mock_cls.return_value.stop.return_value = "luxd stopped."
            result = runner.invoke(app, ["hub", "stop"])
        assert result.exit_code == 0
        assert "luxd stopped." in result.output
        mock_cls.return_value.stop.assert_called_once()

    def test_stop_reports_a_failed_supervisor_call_not_success(self) -> None:
        """Regression: the supervisor rejecting the stop used to be silently
        reported as "luxd stopped." (Bugbot HIGH)."""
        from punt_service import ServiceActionFailedError

        with patch("punt_lux.cli.hub.HubServiceManager") as mock_cls:
            mock_cls.return_value.stop.side_effect = ServiceActionFailedError(
                "luxd stop failed. See ~/.punt-labs/lux/logs/lux.log for details."
            )
            result = runner.invoke(app, ["hub", "stop"])
        assert result.exit_code == 1
        assert "luxd stop failed" in result.output
        assert "luxd stopped." not in result.output


class TestHubRestart:
    def test_restart_routes_through_the_service_manager(self) -> None:
        """The CLI's restart handler must call HubRestart, not touch the pid
        file so binding does not fail with ENOENT."""
        with patch("punt_lux.cli.hub.HubRestart") as mock_cls:
            mock_cls.return_value.run.return_value = "luxd restarted (port 8430)"
            result = runner.invoke(app, ["hub", "restart"])
        assert result.exit_code == 0
        assert "luxd restarted (port 8430)" in result.output
        mock_cls.return_value.run.assert_called_once()

    def test_restart_reports_supervisor_failure(self) -> None:
        from punt_lux.service.hub_restart import HubRestartError

        with patch("punt_lux.cli.hub.HubRestart") as mock_cls:
            mock_cls.return_value.run.side_effect = HubRestartError(
                "luxd restart failed. See ~/.punt-labs/lux/logs/ for details."
            )
            result = runner.invoke(app, ["hub", "restart"])
        assert result.exit_code == 1
        assert "luxd restart failed" in result.output


class TestHubInstall:
    def test_install_calls_the_service_manager(self) -> None:
        with patch("punt_lux.cli.hub.HubServiceManager") as mock_cls:
            mock_cls.return_value.install.return_value = "luxd running on port 8430."
            result = runner.invoke(app, ["hub", "install"])
        assert result.exit_code == 0
        assert "luxd running on port 8430." in result.output

    def test_a_missing_program_is_one_line_on_stderr_and_exit_1(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PATH", str(tmp_path))
        with FakeLaunchd().patched(tmp_path), patch.object(PortGuard, "guard"):
            result = runner.invoke(app, ["hub", "install"])
        assert result.exit_code == 1
        assert result.stderr == (
            f"Cannot find luxd-hub binary in {tmp_path / '.local/bin'} or on your "
            "PATH. If it is installed, add its folder to PATH and try again. "
            "If not, install it first.\n"
        )
        assert result.stdout == ""
        assert isinstance(result.exception, SystemExit)

    @pytest.mark.parametrize("verb", ["install", "uninstall"])
    def test_a_file_that_cannot_be_changed_is_one_line_on_stderr_and_exit_1(
        self, verb: str
    ) -> None:
        denied = PermissionError("the plist is read-only")
        with patch.object(HubServiceManager, verb, side_effect=denied):
            result = runner.invoke(app, ["hub", verb])
        assert result.exit_code == 1
        assert result.stderr == "the plist is read-only\n"
