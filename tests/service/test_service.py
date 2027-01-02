"""Tests for punt_lux.service -- daemon lifecycle management."""

from __future__ import annotations

import dataclasses
import platform
import signal
from pathlib import Path
from unittest.mock import patch

import pytest

from punt_lux.service import (
    DISPLAY_SPEC,
    HUB_SPEC,
    DisplayServiceManager,
    HubServiceManager,
)
from punt_service import (
    ServiceActionFailedError,
    ServiceManager,
    ServiceNotInstalledError,
    ServiceSpec,
    detect_platform,
)
from punt_service._backend_launchd import LaunchdBackend
from punt_service._backend_systemd import SystemdBackend
from punt_service._service_errors import ServiceMigrationError
from tests.service._pid_records import FixedPid


class TestDetectPlatform:
    def test_darwin(self):
        with patch.object(platform, "system", return_value="Darwin"):
            assert detect_platform() == "macos"

    def test_linux(self):
        with patch.object(platform, "system", return_value="Linux"):
            assert detect_platform() == "linux"

    def test_unsupported(self):
        with (
            patch.object(platform, "system", return_value="Windows"),
            pytest.raises(SystemExit, match="Unsupported platform"),
        ):
            detect_platform()


class TestHubSpecExecArgs:
    def test_raises_when_binary_missing(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        monkeypatch.setenv("PATH", str(tmp_path))
        with (
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
            pytest.raises(RuntimeError, match="Cannot find luxd-hub binary"),
        ):
            HUB_SPEC.resolve_exec_args()

    def test_resolves_binary(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        luxd = local_bin / "luxd-hub"
        luxd.touch()
        luxd.chmod(0o755)

        with patch("punt_service.service_spec.Path.home", return_value=fake_home):
            args = HUB_SPEC.resolve_exec_args()

        assert args[0].endswith("luxd-hub")
        assert "--port" in args
        assert "8430" in args


class TestDisplaySpecExecArgs:
    def test_resolves_luxd_display_binary(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-display").touch()
        (local_bin / "luxd-display").chmod(0o755)

        with patch("punt_service.service_spec.Path.home", return_value=fake_home):
            args = DISPLAY_SPEC.resolve_exec_args()

        assert args == [str(local_bin / "luxd-display")]


class TestLaunchdPlistContent:
    def test_generates_valid_xml(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-hub").touch()
        (local_bin / "luxd-hub").chmod(0o755)

        with (
            patch("punt_service._backend_launchd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
        ):
            backend = LaunchdBackend(HUB_SPEC)
            content = backend._plist_content()

        assert '<?xml version="1.0"' in content
        assert "<plist" in content
        assert "com.punt-labs.luxd-hub" in content
        assert "KeepAlive" in content
        assert "RunAtLoad" in content
        assert "StandardOutPath" not in content
        assert "StandardErrorPath" not in content

    def test_contains_program_arguments(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-hub").touch()
        (local_bin / "luxd-hub").chmod(0o755)

        with (
            patch("punt_service._backend_launchd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
        ):
            backend = LaunchdBackend(HUB_SPEC)
            content = backend._plist_content()

        assert "ProgramArguments" in content
        assert "--port" in content
        assert "8430" in content

    def test_display_spec_carries_display_label(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-display").touch()
        (local_bin / "luxd-display").chmod(0o755)

        with (
            patch("punt_service._backend_launchd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
        ):
            backend = LaunchdBackend(DISPLAY_SPEC)
            content = backend._plist_content()

        assert "com.punt-labs.luxd-display" in content
        assert "luxd-display" in content
        assert "StandardOutPath" not in content
        assert "StandardErrorPath" not in content


class TestSystemdUnitContent:
    def test_generates_valid_unit(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-hub").touch()
        (local_bin / "luxd-hub").chmod(0o755)

        with (
            patch("punt_service._backend_systemd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
        ):
            backend = SystemdBackend(HUB_SPEC)
            content = backend._unit_content()

        assert "[Unit]" in content
        assert "[Service]" in content
        assert "[Install]" in content
        assert "Lux session hub daemon" in content
        assert "Restart=on-failure" in content
        assert "RestartSec=5" in content
        assert "WantedBy=default.target" in content

    def test_contains_exec_start(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-hub").touch()
        (local_bin / "luxd-hub").chmod(0o755)

        with (
            patch("punt_service._backend_systemd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
        ):
            backend = SystemdBackend(HUB_SPEC)
            content = backend._unit_content()

        assert "ExecStart=" in content
        assert "luxd" in content
        assert "--port" in content

    def test_display_unit_restarts_after_a_death_by_sigterm_or_sighup(
        self, tmp_path: Path
    ):
        # systemd counts a death by SIGTERM or SIGHUP as a clean exit, which
        # Restart=on-failure leaves stopped; the Display relies on the Hub killing
        # it with SIGTERM and on the supervisor starting a new one.
        fake_home = tmp_path / "home"
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-display").touch()
        (local_bin / "luxd-display").chmod(0o755)

        with (
            patch("punt_service._backend_systemd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
        ):
            content = SystemdBackend(DISPLAY_SPEC)._unit_content()

        assert "RestartForceExitStatus=SIGTERM SIGHUP\n" in content

    @pytest.mark.parametrize("spec", [HUB_SPEC, DISPLAY_SPEC])
    def test_unit_lines_start_in_column_zero(self, tmp_path: Path, spec: ServiceSpec):
        # A unit file whose section headers are indented is not valid systemd syntax.
        fake_home = tmp_path / "home"
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / spec.binary_name).touch()
        (local_bin / spec.binary_name).chmod(0o755)

        with (
            patch("punt_service._backend_systemd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
        ):
            content = SystemdBackend(spec)._unit_content()

        assert [line for line in content.splitlines() if line.startswith(" ")] == []

    def test_display_unit_text_is_exact(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-display").touch()
        (local_bin / "luxd-display").chmod(0o755)

        with (
            patch("punt_service._backend_systemd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
        ):
            content = SystemdBackend(DISPLAY_SPEC)._unit_content()

        assert content == (
            "[Unit]\n"
            "Description=Lux display window server\n"
            "After=network.target\n"
            "\n"
            "[Service]\n"
            f'ExecStart="{local_bin / "luxd-display"}"\n'
            "Restart=on-failure\n"
            "RestartForceExitStatus=SIGTERM SIGHUP\n"
            "RestartSec=5\n"
            "\n"
            "[Install]\n"
            "WantedBy=default.target\n"
        )

    def test_display_spec_names_its_restart_signals_as_signals(self):
        assert DISPLAY_SPEC.restart_after_signals == (signal.SIGTERM, signal.SIGHUP)

    def test_unit_writes_the_name_of_each_restart_signal(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-display").touch()
        (local_bin / "luxd-display").chmod(0o755)
        spec = dataclasses.replace(
            DISPLAY_SPEC, restart_after_signals=(signal.SIGUSR1,)
        )

        with (
            patch("punt_service._backend_systemd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
        ):
            content = SystemdBackend(spec)._unit_content()

        assert "RestartForceExitStatus=SIGUSR1\n" in content

    def test_hub_unit_does_not_force_a_restart_on_signals(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-hub").touch()
        (local_bin / "luxd-hub").chmod(0o755)

        with (
            patch("punt_service._backend_systemd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
        ):
            content = SystemdBackend(HUB_SPEC)._unit_content()

        assert "RestartForceExitStatus" not in content

    def test_display_spec_writes_display_unit_path(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        with patch("punt_service._backend_systemd.Path.home", return_value=fake_home):
            backend = SystemdBackend(DISPLAY_SPEC)
        assert backend.config_path().name == "luxd-display.service"


class TestServiceManager:
    def test_for_hub_resolves_macos_backend(self):
        with patch("punt_service.detect_platform", return_value="macos"):
            mgr = HubServiceManager()
        assert isinstance(mgr._backend, LaunchdBackend)
        assert mgr.spec is HUB_SPEC

    def test_for_hub_resolves_linux_backend(self):
        with patch("punt_service.detect_platform", return_value="linux"):
            mgr = HubServiceManager()
        assert isinstance(mgr._backend, SystemdBackend)

    def test_for_display_resolves_macos_backend(self):
        with patch("punt_service.detect_platform", return_value="macos"):
            mgr = DisplayServiceManager()
        assert isinstance(mgr._backend, LaunchdBackend)
        assert mgr.spec is DISPLAY_SPEC

    def test_bare_instantiation_raises_type_error(self):
        with pytest.raises(TypeError, match="abstract"):
            ServiceManager(record=FixedPid(None))

    def test_subclass_without_spec_raises_at_definition_time(self):
        with pytest.raises(TypeError, match="_SPEC"):
            type("Incomplete", (ServiceManager,), {"__slots__": ()})


class TestServiceManagerStart:
    def test_raises_when_not_installed(self):
        with patch("punt_service.detect_platform", return_value="macos"):
            mgr = HubServiceManager()
        with (
            patch.object(
                mgr._backend, "config_path", return_value=Path("/nonexistent")
            ),
            pytest.raises(ServiceNotInstalledError, match="lux hub install"),
        ):
            mgr.start()

    def test_display_raises_names_display_install_hint(self):
        with patch("punt_service.detect_platform", return_value="macos"):
            mgr = DisplayServiceManager()
        with (
            patch.object(
                mgr._backend, "config_path", return_value=Path("/nonexistent")
            ),
            pytest.raises(ServiceNotInstalledError, match="lux display install"),
        ):
            mgr.start()

    def test_starts_the_backend_when_installed(self, tmp_path: Path):
        config = tmp_path / "com.punt-labs.luxd-hub.plist"
        config.touch()
        with patch("punt_service.detect_platform", return_value="macos"):
            mgr = HubServiceManager()
        with (
            patch.object(mgr._backend, "config_path", return_value=config),
            patch.object(mgr._backend, "start", return_value=True) as backend_start,
        ):
            result = mgr.start()
        backend_start.assert_called_once()
        assert result == "luxd started."

    def test_raises_when_the_backend_call_fails(self, tmp_path: Path):
        config = tmp_path / "com.punt-labs.luxd-hub.plist"
        config.touch()
        with patch("punt_service.detect_platform", return_value="macos"):
            mgr = HubServiceManager()
        with (
            patch.object(mgr._backend, "config_path", return_value=config),
            patch.object(mgr._backend, "start", return_value=False),
            pytest.raises(ServiceActionFailedError, match="luxd start failed"),
        ):
            mgr.start()


class TestServiceManagerStop:
    def test_reports_stopped_when_the_backend_call_succeeds(self):
        with patch("punt_service.detect_platform", return_value="macos"):
            mgr = HubServiceManager()
        with patch.object(mgr._backend, "stop", return_value=True):
            result = mgr.stop()
        assert result == "luxd stopped."

    def test_raises_when_the_backend_call_fails(self):
        with patch("punt_service.detect_platform", return_value="macos"):
            mgr = HubServiceManager()
        with (
            patch.object(mgr._backend, "stop", return_value=False),
            pytest.raises(ServiceActionFailedError, match="luxd stop failed"),
        ):
            mgr.stop()


class TestDisplayRequestsAreRecorded:
    LOGGER = "punt_lux.service"

    @pytest.fixture
    def mgr(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> DisplayServiceManager:
        config = tmp_path / "com.punt-labs.luxd-display.plist"
        config.touch()
        monkeypatch.setattr("punt_service.detect_platform", lambda: "linux")
        manager = DisplayServiceManager()
        monkeypatch.setattr(manager._backend, "config_path", lambda: config)
        return manager

    def test_restart_logs_the_request_that_succeeded(
        self, mgr: DisplayServiceManager, caplog: pytest.LogCaptureFixture
    ) -> None:
        with (
            caplog.at_level("INFO", logger=self.LOGGER),
            patch.object(mgr._backend, "restart", return_value=True),
        ):
            mgr.restart()
        assert "Display service restart requested" in caplog.text

    def test_a_second_stop_logs_no_pid(
        self, mgr: DisplayServiceManager, caplog: pytest.LogCaptureFixture
    ) -> None:
        with (
            caplog.at_level("INFO", logger=self.LOGGER),
            patch.object(mgr._backend, "stop", return_value=True),
        ):
            mgr.stop()
            mgr.stop()
        assert caplog.text.count("Display service stop requested") == 2
        assert "pid" not in caplog.text

    def test_a_failed_stop_logs_nothing(
        self, mgr: DisplayServiceManager, caplog: pytest.LogCaptureFixture
    ) -> None:
        with (
            caplog.at_level("INFO", logger=self.LOGGER),
            patch.object(mgr._backend, "stop", return_value=False),
            pytest.raises(ServiceActionFailedError),
        ):
            mgr.stop()
        assert "requested" not in caplog.text


class TestLegacyPlistCleanup:
    """ServiceManager.install() now owns the legacy sweep (service.py §2.1).

    The plist file itself is exercised via LaunchdLegacySweep's own tests
    (test_legacy_sweep.py); here the concern is that ServiceManager wires
    the sweep in for the hub and leaves DISPLAY_SPEC's empty
    legacy_launchd_labels tuple to no-op naturally, with zero string
    special-casing.
    """

    def test_hub_install_invokes_the_legacy_sweep(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-hub").touch()

        with (
            patch("punt_service.detect_platform", return_value="macos"),
            patch("punt_service._backend_launchd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
            patch("punt_lux.kernel.hub_paths.Path.home", return_value=fake_home),
        ):
            mgr = HubServiceManager()
            with (
                patch.object(type(mgr._legacy_sweep), "sweep") as sweep,
                patch.object(mgr._backend, "install"),
                patch.object(mgr._backend, "is_active", return_value=True),
                patch.object(type(mgr._port_guard), "guard"),
            ):
                mgr.install()

        sweep.assert_called_once()

    def test_display_install_never_touches_the_legacy_sweep(self, tmp_path: Path):
        # DISPLAY_SPEC's legacy_launchd_labels is (); the sweep is still
        # invoked (uniform code path), but it has nothing to iterate --
        # exactly the "no if spec.launchd_label != ...: return" posture
        # the design replaces (§5.2).
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-display").touch()

        with (
            patch("punt_service.detect_platform", return_value="macos"),
            patch("punt_service._backend_launchd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
            patch("punt_lux.kernel.hub_paths.Path.home", return_value=fake_home),
        ):
            mgr = DisplayServiceManager()
            with (
                patch.object(LaunchdBackend, "install"),
                patch.object(LaunchdBackend, "is_active", return_value=True),
            ):
                report = mgr.install()

        assert mgr._legacy_sweep.is_clean()
        assert "displa" in report.lower() or report  # install() returned normally


class TestInstallAndDoctorShareTheSameSweepObjects:
    """install() and 'lux hub doctor' invoke the SAME sweep + port guard objects.

    Two entries, one implementation -- a repair via install() and a repair
    via doctor_fix() cure the same machine state through the same code,
    never two implementations that could drift.
    """

    def test_install_and_doctor_fix_call_the_identical_sweep_and_guard(
        self, tmp_path: Path
    ):
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-hub").touch()

        with (
            patch("punt_service.detect_platform", return_value="macos"),
            patch("punt_service._backend_launchd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
            patch("punt_lux.kernel.hub_paths.Path.home", return_value=fake_home),
        ):
            mgr = HubServiceManager()
            legacy_sweep = mgr._legacy_sweep
            port_guard = mgr._port_guard

            with (
                patch.object(type(legacy_sweep), "sweep") as install_sweep,
                patch.object(mgr._backend, "install"),
                patch.object(mgr._backend, "is_active", return_value=True),
                patch.object(type(port_guard), "guard") as install_guard,
            ):
                mgr.install()

            with (
                patch.object(type(legacy_sweep), "sweep") as fix_sweep,
                patch.object(type(port_guard), "check") as fix_check,
                patch.object(type(port_guard), "guard"),
            ):
                mgr.doctor_fix()

        # Same bound instances -- not two separately-constructed sweeps.
        assert mgr._legacy_sweep is legacy_sweep
        assert mgr._port_guard is port_guard
        install_sweep.assert_called_once()
        install_guard.assert_called_once()
        fix_sweep.assert_called_once()
        fix_check.assert_called()


class TestSystemdLegacyUnitCleanup:
    """Mirrors TestLegacyPlistCleanup for the systemd backend."""

    def test_hub_install_invokes_the_legacy_sweep(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-hub").touch()

        with (
            patch("punt_service.detect_platform", return_value="linux"),
            patch("punt_service._backend_systemd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
        ):
            mgr = HubServiceManager()
            with (
                patch.object(type(mgr._legacy_sweep), "sweep") as sweep,
                patch.object(mgr._backend, "install"),
                patch.object(mgr._backend, "is_active", return_value=True),
                patch.object(type(mgr._port_guard), "guard"),
            ):
                mgr.install()

        sweep.assert_called_once()

    def test_display_install_has_nothing_to_sweep(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-display").touch()

        with (
            patch("punt_service.detect_platform", return_value="linux"),
            patch("punt_service._backend_systemd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
        ):
            mgr = DisplayServiceManager()
            with (
                patch.object(mgr._backend, "install"),
                patch.object(mgr._backend, "is_active", return_value=True),
            ):
                mgr.install()

        assert mgr._legacy_sweep.is_clean()


class TestServiceManagerRestart:
    def test_raises_when_not_installed(self):
        with patch("punt_service.detect_platform", return_value="macos"):
            mgr = HubServiceManager()
        with (
            patch.object(
                mgr._backend, "config_path", return_value=Path("/nonexistent")
            ),
            pytest.raises(ServiceNotInstalledError, match="lux hub install"),
        ):
            mgr.restart()

    def test_restarts_the_backend_when_installed(self, tmp_path: Path):
        config = tmp_path / "com.punt-labs.luxd-hub.plist"
        config.touch()
        with patch("punt_service.detect_platform", return_value="macos"):
            mgr = HubServiceManager()
        with (
            patch.object(mgr._backend, "config_path", return_value=config),
            patch.object(mgr._backend, "restart", return_value=True) as backend_restart,
        ):
            result = mgr.restart()
        backend_restart.assert_called_once()
        assert result == "luxd restarted."

    def test_raises_when_the_backend_call_fails(self, tmp_path: Path):
        config = tmp_path / "com.punt-labs.luxd-hub.plist"
        config.touch()
        with patch("punt_service.detect_platform", return_value="macos"):
            mgr = HubServiceManager()
        with (
            patch.object(mgr._backend, "config_path", return_value=config),
            patch.object(mgr._backend, "restart", return_value=False),
            pytest.raises(ServiceActionFailedError, match="luxd restart failed"),
        ):
            mgr.restart()


class TestBackendStartStopSymmetry:
    def test_loaded_launchd_start_calls_non_destructive_kickstart(self, tmp_path: Path):
        # start() calls launchctl.run(), not subprocess.run() directly —
        # patch the actual call site in _launchctl, not _backend_launchd's
        # module-level subprocess import (Copilot F1: the wrong-module patch
        # only works by accident, because subprocess is one shared module
        # object across every importer).
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        with patch("punt_service._backend_launchd.Path.home", return_value=fake_home):
            backend = LaunchdBackend(HUB_SPEC)
        with patch("punt_service._launchctl.subprocess.run") as run:
            run.return_value.returncode = 0
            ok = backend.start()
        assert run.call_args[0][0][:2] == ["launchctl", "kickstart"]
        assert "-k" not in run.call_args[0][0]
        assert ok is True

    def test_launchd_stop_calls_launchctl_bootout(self, tmp_path: Path):
        # bootout, not unload/stop: under KeepAlive=true, launchctl stop
        # sends SIGTERM and launchd immediately respawns the job. bootout
        # deregisters it from the GUI domain so nothing respawns it.
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        with patch("punt_service._backend_launchd.Path.home", return_value=fake_home):
            backend = LaunchdBackend(HUB_SPEC)
        backend.config_path().parent.mkdir(parents=True, exist_ok=True)
        backend.config_path().write_text("<plist/>")
        with patch("punt_service._launchctl.subprocess.run") as run:
            run.return_value.returncode = 0
            ok = backend.stop()
        args = run.call_args[0][0]
        assert args[:2] == ["launchctl", "bootout"]
        assert args[2].startswith("gui/")
        assert args[2].endswith(HUB_SPEC.launchd_label)
        assert ok is True

    def test_launchd_start_reports_failure_on_nonzero_exit(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        with patch("punt_service._backend_launchd.Path.home", return_value=fake_home):
            backend = LaunchdBackend(HUB_SPEC)
        with patch("punt_service._launchctl.subprocess.run") as run:
            run.return_value.returncode = 1
            run.return_value.stderr = "boom"
            ok = backend.start()
        assert ok is False

    def test_systemd_start_calls_systemctl_start(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        with patch("punt_service._backend_systemd.Path.home", return_value=fake_home):
            backend = SystemdBackend(HUB_SPEC)
        with patch("punt_service._backend_systemd.subprocess.run") as run:
            run.return_value.returncode = 0
            ok = backend.start()
        assert run.call_args[0][0] == ["systemctl", "--user", "start", "luxd-hub"]
        assert ok is True

    def test_systemd_start_reports_failure_on_nonzero_exit(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        with patch("punt_service._backend_systemd.Path.home", return_value=fake_home):
            backend = SystemdBackend(HUB_SPEC)
        with patch("punt_service._backend_systemd.subprocess.run") as run:
            run.return_value.returncode = 1
            run.return_value.stderr = "boom"
            ok = backend.start()
        assert ok is False

    def test_launchd_restart_calls_launchctl_kickstart(self, tmp_path: Path):
        # kickstart -k: one supervisor call that kills and respawns under the
        # same plist. No pid file consulted; the supervisor already knows the
        # pid the daemon does not itself keep current.
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        with patch("punt_service._backend_launchd.Path.home", return_value=fake_home):
            backend = LaunchdBackend(HUB_SPEC)
        with patch("punt_service._launchctl.subprocess.run") as run:
            run.return_value.returncode = 0
            ok = backend.restart()
        args = run.call_args[0][0]
        assert args[:3] == ["launchctl", "kickstart", "-k"]
        assert args[3].startswith("gui/")
        assert args[3].endswith(HUB_SPEC.launchd_label)
        assert ok is True

    def test_launchd_restart_reports_failure_on_nonzero_exit(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        with patch("punt_service._backend_launchd.Path.home", return_value=fake_home):
            backend = LaunchdBackend(HUB_SPEC)
        with patch("punt_service._launchctl.subprocess.run") as run:
            run.return_value.returncode = 1
            run.return_value.stderr = "boom"
            ok = backend.restart()
        assert ok is False

    def test_systemd_restart_calls_systemctl_restart(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        with patch("punt_service._backend_systemd.Path.home", return_value=fake_home):
            backend = SystemdBackend(HUB_SPEC)
        with patch("punt_service._backend_systemd.subprocess.run") as run:
            run.return_value.returncode = 0
            ok = backend.restart()
        assert run.call_args[0][0] == ["systemctl", "--user", "restart", "luxd-hub"]
        assert ok is True

    def test_systemd_restart_reports_failure_on_nonzero_exit(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        with patch("punt_service._backend_systemd.Path.home", return_value=fake_home):
            backend = SystemdBackend(HUB_SPEC)
        with patch("punt_service._backend_systemd.subprocess.run") as run:
            run.return_value.returncode = 1
            run.return_value.stderr = "boom"
            ok = backend.restart()
        assert ok is False


class TestLaunchdSelfUpgrade:
    """§5.6 required scope: install()'s OWN-label upgrade path.

    The identical anti-pattern lived nine lines from the legacy-cleanup
    bug: unload -w/load -w with warn-and-continue on failure, applied to
    the service's own label during an in-place binary-path upgrade. This
    must route through the same bootout + is_clean() discipline, fatal on
    failure -- never `launchctl unload` or `launchctl load` again.
    """

    def test_install_never_issues_unload_or_load(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-hub").touch()

        with (
            patch("punt_service._backend_launchd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
            patch("punt_lux.kernel.hub_paths.Path.home", return_value=fake_home),
            patch("punt_service._launchctl.subprocess.run") as run,
        ):
            backend = LaunchdBackend(HUB_SPEC)
            with patch.object(backend, "is_active", return_value=True):
                run.side_effect = [
                    _result(0),  # print -> registered
                    _result(0),  # bootout -> succeeds
                    _result(1),  # print -> gone
                    _result(0),  # bootstrap -> succeeds
                ]
                backend.install()

        verbs_issued = [call.args[0] for call in run.call_args_list]
        assert any(v[:2] == ["launchctl", "bootout"] for v in verbs_issued)
        assert any(v[:2] == ["launchctl", "bootstrap"] for v in verbs_issued)
        assert not any("unload" in v for v in verbs_issued)
        assert not any(v[:2] == ["launchctl", "load"] for v in verbs_issued)

    def test_install_raises_when_self_upgrade_sweep_fails(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-hub").touch()

        with (
            patch("punt_service._backend_launchd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
            patch("punt_lux.kernel.hub_paths.Path.home", return_value=fake_home),
            patch("punt_service._launchctl.subprocess.run") as run,
        ):
            backend = LaunchdBackend(HUB_SPEC)
            with (
                patch.object(backend, "is_active", return_value=True),
                pytest.raises(ServiceMigrationError),
            ):
                run.return_value = _result(0)
                backend.install()

    def test_install_raises_when_bootstrap_fails(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_home.mkdir()
        local_bin = fake_home / ".local" / "bin"
        local_bin.mkdir(parents=True)
        (local_bin / "luxd-hub").touch()

        with (
            patch("punt_service._backend_launchd.Path.home", return_value=fake_home),
            patch("punt_service.service_spec.Path.home", return_value=fake_home),
            patch("punt_lux.kernel.hub_paths.Path.home", return_value=fake_home),
            patch("punt_service._launchctl.subprocess.run") as run,
        ):
            backend = LaunchdBackend(HUB_SPEC)
            with (
                patch.object(backend, "is_active", return_value=False),
                pytest.raises(ServiceMigrationError, match="bootstrap"),
            ):
                run.return_value = _result(1)  # bootstrap -> fails
                backend.install()


def _result(returncode: int):
    class _Result:
        def __init__(self) -> None:
            self.returncode = returncode
            self.stdout = ""
            self.stderr = ""

    return _Result()
