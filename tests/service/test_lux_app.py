"""``Lux.app`` is put in ``~/Applications``, kept current, and taken away."""

from __future__ import annotations

import logging
import os
import plistlib
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest

from punt_lux.service import DISPLAY_SPEC, DisplayServiceManager, lux_app
from punt_lux.service.lux_app import LuxApp, LuxAppError
from punt_service import ServiceNotInstalledError
from tests.service._fake_launchd import FakeLaunchd

_ID = "com.punt-labs.luxd-display"


def _write_contents(contents: Path, *, bundle_id: str = _ID, code: str = "one") -> Path:
    """Write a small stand-in for the packaged ``Contents`` folder."""
    (contents / "MacOS").mkdir(parents=True, exist_ok=True)
    (contents / "Resources").mkdir(exist_ok=True)
    info = plistlib.dumps({"CFBundleIdentifier": bundle_id})
    (contents / "Info.plist").write_bytes(info)
    (contents / "Resources/Lux.icns").write_bytes(b"icon")
    (contents / "MacOS/Lux").write_text(code)
    (contents / "MacOS/Lux").chmod(0o755)
    return contents


@pytest.fixture
def home(tmp_path: Path) -> Path:
    """Lay out a home as ``uv tool install`` leaves it."""
    home = tmp_path / "home"
    environment = home / ".local/share/uv/tools/punt-lux/bin"
    links = home / ".local/bin"
    environment.mkdir(parents=True)
    links.mkdir(parents=True)
    for name in ("python", "luxd-display"):
        (environment / name).touch()
    (links / "luxd-display").symlink_to(environment / "luxd-display")
    return home


@pytest.fixture
def packaged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    contents = _write_contents(tmp_path / "package/macos_app/Contents")
    monkeypatch.setattr(lux_app, "_PACKAGED", contents)
    return contents


@pytest.fixture
def applications(home: Path) -> Path:
    return home / "Applications"


@pytest.fixture
def app(packaged: Path, applications: Path) -> LuxApp:
    assert packaged.is_dir()
    return LuxApp(applications)


def _foreign(applications: Path) -> Path:
    """Put someone else's ``Lux.app`` in the way and return its program."""
    contents = applications / "Lux.app/Contents"
    return _write_contents(contents, bundle_id="org.example.lux") / "MacOS/Lux"


class TestLuxApp:
    def test_the_first_copy_is_whole_and_leaves_nothing_else(
        self, app: LuxApp, applications: Path
    ) -> None:
        app.put_in_place()
        assert app.matches_package
        assert app.launcher == applications / "Lux.app/Contents/MacOS/Lux"
        assert os.access(app.launcher, os.X_OK)
        assert [path.name for path in applications.iterdir()] == ["Lux.app"]

    def test_an_unchanged_app_is_left_alone(self, app: LuxApp) -> None:
        app.put_in_place()
        before = app.launcher.stat().st_ino
        app.put_in_place()
        assert app.launcher.stat().st_ino == before

    def test_a_changed_app_replaces_every_old_file(
        self, app: LuxApp, packaged: Path, applications: Path
    ) -> None:
        app.put_in_place()
        (applications / "Lux.app/Contents/Resources/old.txt").touch()
        _write_contents(packaged, code="two")
        assert not app.matches_package
        app.put_in_place()
        assert LuxApp(applications).matches_package
        assert app.launcher.read_text() == "two"
        assert not (applications / "Lux.app/Contents/Resources/old.txt").exists()
        assert [path.name for path in applications.iterdir()] == ["Lux.app"]

    def test_a_launcher_that_lost_its_executable_bit_is_replaced(
        self, app: LuxApp
    ) -> None:
        app.put_in_place()
        app.launcher.chmod(0o644)
        app.put_in_place()
        assert os.access(app.launcher, os.X_OK)

    def test_a_bad_copy_is_refused_and_the_old_app_stays(
        self, app: LuxApp, packaged: Path, applications: Path
    ) -> None:
        app.put_in_place()
        _write_contents(packaged, code="two")

        def damaged(_source: Path, target: Path) -> Path:
            return _write_contents(target, code="tw")

        with (
            patch("shutil.copytree", side_effect=damaged),
            pytest.raises(LuxAppError, match="damaged"),
        ):
            app.put_in_place()
        assert app.launcher.read_text() == "one"
        assert [path.name for path in applications.iterdir()] == ["Lux.app"]

    def test_the_old_app_comes_back_when_the_new_one_cannot_be_renamed(
        self, app: LuxApp, packaged: Path
    ) -> None:
        app.put_in_place()
        _write_contents(packaged, code="two")
        rename = Path.rename

        def refuse_new(source: Path, target: Path) -> Path:
            if source.name == "new":
                raise PermissionError("denied")
            return rename(source, target)

        with (
            patch.object(Path, "rename", refuse_new),
            pytest.raises(LuxAppError, match="denied"),
        ):
            app.put_in_place()
        assert app.launcher.read_text() == "one"

    def test_an_app_with_another_bundle_id_is_never_touched(
        self, app: LuxApp, applications: Path
    ) -> None:
        program = _foreign(applications)
        with pytest.raises(LuxAppError, match="another program"):
            app.put_in_place()
        app.remove()
        assert program.read_text() == "one"
        assert plistlib.loads((program.parents[1] / "Info.plist").read_bytes()) == {
            "CFBundleIdentifier": "org.example.lux"
        }

    @pytest.mark.parametrize("info", [None, b"not a plist", b"<plist><dict></plist>"])
    def test_an_app_that_does_not_say_whose_it_is_is_never_touched(
        self, app: LuxApp, applications: Path, info: bytes | None
    ) -> None:
        program = _foreign(applications)
        path = program.parents[1] / "Info.plist"
        path.unlink()
        if info is not None:
            path.write_bytes(info)
        with pytest.raises(LuxAppError, match="another program"):
            app.put_in_place()
        app.remove()
        assert program.exists()

    @pytest.mark.skipif(os.geteuid() == 0, reason="root ignores folder permissions")
    def test_an_unwritable_folder_is_reported(
        self, app: LuxApp, applications: Path
    ) -> None:
        applications.mkdir()
        applications.chmod(0o500)
        try:
            with pytest.raises(LuxAppError, match="Permission denied"):
                app.put_in_place()
        finally:
            applications.chmod(0o700)
        assert not list(applications.iterdir())

    def test_a_package_without_the_app_is_reported(
        self, app: LuxApp, packaged: Path, applications: Path
    ) -> None:
        shutil.rmtree(packaged)
        with pytest.raises(LuxAppError, match="has no app"):
            app.put_in_place()
        assert not applications.exists()

    def test_remove_deletes_only_the_app(self, app: LuxApp, applications: Path) -> None:
        app.put_in_place()
        (applications / "Other.app").mkdir()
        app.remove()
        app.remove()
        assert [path.name for path in applications.iterdir()] == ["Other.app"]


@pytest.fixture
def plist_path(home: Path) -> Path:
    return home / "Library/LaunchAgents" / f"{_ID}.plist"


def _program(plist_path: Path) -> str:
    """Return what launchd would start: the launcher, or the bare command."""
    plist = plistlib.loads(plist_path.read_bytes())
    return str(plist.get("Program", plist["ProgramArguments"][0]))


@pytest.mark.usefixtures("packaged")
class TestDisplayServiceUsesTheApp:
    def test_install_starts_the_app_once(self, home: Path, plist_path: Path) -> None:
        launchd = FakeLaunchd()
        with launchd.patched(home):
            message = DisplayServiceManager().install()
        assert _program(plist_path) == str(
            home / "Applications/Lux.app/Contents/MacOS/Lux"
        )
        assert launchd.verbs == ["bootstrap"]
        assert "Lux.app" not in message

    def test_a_second_install_does_nothing(self, home: Path) -> None:
        launchd = FakeLaunchd()
        with launchd.patched(home):
            DisplayServiceManager().install()
            message = DisplayServiceManager().install()
        assert "already installed and up to date" in message
        assert launchd.verbs == ["bootstrap"]

    @pytest.mark.parametrize("problem", ["foreign", "missing", "bad copy", "no python"])
    def test_without_the_app_the_plist_is_the_plain_one_and_the_user_is_told(
        self,
        home: Path,
        packaged: Path,
        plist_path: Path,
        caplog: pytest.LogCaptureFixture,
        problem: str,
    ) -> None:
        if problem == "foreign":
            _foreign(home / "Applications")
        elif problem == "missing":
            shutil.rmtree(packaged)
        elif problem == "no python":
            (home / ".local/share/uv/tools/punt-lux/bin/python").unlink()
        launchd = FakeLaunchd()
        damaged = patch("shutil.copytree", side_effect=OSError("disk full"))
        with launchd.patched(home), caplog.at_level(logging.WARNING):
            if problem == "bad copy":
                with damaged:
                    message = DisplayServiceManager().install()
            else:
                message = DisplayServiceManager().install()
        plist = plistlib.loads(plist_path.read_bytes())
        assert "Program" not in plist
        assert plist["ProgramArguments"] == [str(home / ".local/bin/luxd-display")]
        assert launchd.starts == 1
        told = [line for line in message.splitlines() if "Lux.app" in line]
        assert len(told) == 1
        assert "Lux still opens" in told[0]
        warnings = [r for r in caplog.records if "Lux.app" in r.getMessage()]
        assert [record.levelno for record in warnings] == [logging.WARNING]

    def test_an_app_that_can_no_longer_be_updated_falls_back_to_the_plain_plist(
        self, home: Path, packaged: Path, plist_path: Path
    ) -> None:
        launchd = FakeLaunchd()
        with launchd.patched(home):
            manager = DisplayServiceManager()
            manager.install()
            _write_contents(packaged, code="two")
            with patch("shutil.copytree", side_effect=OSError("disk full")):
                manager.restart()
        assert _program(plist_path) == str(home / ".local/bin/luxd-display")

    def test_restart_loads_a_changed_plist_once_with_no_kickstart(
        self, home: Path, plist_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        plist_path.parent.mkdir(parents=True)
        plist_path.write_text("the plist of an older Lux")
        launchd = FakeLaunchd(loaded=True)
        with launchd.patched(home), caplog.at_level(logging.INFO):
            assert DisplayServiceManager().restart() == "luxd-display restarted."
        assert launchd.verbs == ["bootout", "bootstrap"]
        assert launchd.starts == 1
        assert _program(plist_path).endswith("Lux.app/Contents/MacOS/Lux")
        assert "Display service restart requested" in caplog.text

    def test_restart_kickstarts_when_nothing_changed(self, home: Path) -> None:
        launchd = FakeLaunchd()
        with launchd.patched(home):
            DisplayServiceManager().install()
            DisplayServiceManager().restart()
        assert launchd.verbs == ["bootstrap", "kickstart"]

    def test_restart_restores_an_app_the_user_threw_away(self, home: Path) -> None:
        launchd = FakeLaunchd()
        launcher = home / "Applications/Lux.app/Contents/MacOS/Lux"
        with launchd.patched(home):
            DisplayServiceManager().install()
            shutil.rmtree(home / "Applications/Lux.app")
            DisplayServiceManager().restart()
        assert launcher.exists()
        assert launchd.starts == 2

    @pytest.mark.parametrize("is_loaded", [True, False])
    def test_start_restores_an_app_the_user_threw_away(
        self, home: Path, *, is_loaded: bool
    ) -> None:
        launchd = FakeLaunchd()
        launcher = home / "Applications/Lux.app/Contents/MacOS/Lux"
        with launchd.patched(home):
            DisplayServiceManager().install()
            if not is_loaded:
                DisplayServiceManager().stop()
            shutil.rmtree(home / "Applications/Lux.app")
            message = DisplayServiceManager().start()
        assert launcher.exists()
        assert launchd.starts == 2
        assert message == "luxd-display started."

    @pytest.mark.parametrize("is_loaded", [True, False])
    def test_start_says_when_the_app_cannot_be_put_back(
        self, home: Path, packaged: Path, plist_path: Path, *, is_loaded: bool
    ) -> None:
        launchd = FakeLaunchd()
        with launchd.patched(home):
            DisplayServiceManager().install()
            if not is_loaded:
                DisplayServiceManager().stop()
            shutil.rmtree(home / "Applications/Lux.app")
            shutil.rmtree(packaged)
            started, note = DisplayServiceManager().start().splitlines()
        assert started == "luxd-display started."
        assert "Lux still opens" in note
        assert _program(plist_path) == str(home / ".local/bin/luxd-display")
        assert launchd.starts == 2

    def test_start_before_install_puts_nothing_in_place(self, home: Path) -> None:
        launchd = FakeLaunchd()
        with launchd.patched(home), pytest.raises(ServiceNotInstalledError):
            DisplayServiceManager().start()
        assert not (home / "Applications").exists()

    def test_restart_after_stop_starts_the_display_once(self, home: Path) -> None:
        launchd = FakeLaunchd()
        with launchd.patched(home):
            DisplayServiceManager().install()
            DisplayServiceManager().stop()
            DisplayServiceManager().restart()
        assert launchd.verbs == ["bootstrap", "bootout", "bootstrap"]
        assert launchd.starts == 2

    def test_restart_before_install_puts_nothing_in_place(self, home: Path) -> None:
        launchd = FakeLaunchd()
        with launchd.patched(home), pytest.raises(ServiceNotInstalledError):
            DisplayServiceManager().restart()
        assert not (home / "Applications").exists()

    def test_stop_keeps_the_app_and_the_plist(
        self, home: Path, plist_path: Path
    ) -> None:
        launchd = FakeLaunchd()
        with launchd.patched(home):
            DisplayServiceManager().install()
            DisplayServiceManager().stop()
        assert not launchd.is_loaded
        assert plist_path.exists()
        assert (home / "Applications/Lux.app").exists()

    def test_uninstall_deletes_the_plist_then_unloads_then_deletes_the_app(
        self, home: Path, plist_path: Path
    ) -> None:
        app = home / "Applications/Lux.app"
        launchd = FakeLaunchd(plist_path, app)
        with launchd.patched(home):
            DisplayServiceManager().install()
            message = DisplayServiceManager().uninstall()
        assert launchd.existed_at("bootout") == (False, True)
        assert not app.exists()
        assert not launchd.is_loaded
        assert "uninstalled" in message

    def test_uninstall_says_when_the_app_cannot_be_deleted(self, home: Path) -> None:
        launchd = FakeLaunchd()
        with launchd.patched(home):
            DisplayServiceManager().install()
            with patch("shutil.rmtree", side_effect=PermissionError("denied")):
                message = DisplayServiceManager().uninstall()
        assert "luxd-display uninstalled" in message
        assert "Lux.app" in message.splitlines()[-1]
        assert "denied" in message.splitlines()[-1]

    def test_linux_has_no_app(self, home: Path) -> None:
        with (
            patch("pathlib.Path.home", return_value=home),
            patch("punt_service.detect_platform", return_value="linux"),
            patch("subprocess.run") as run,
        ):
            run.return_value.returncode = 0
            run.return_value.stdout = "active"
            manager = DisplayServiceManager()
            manager.install()
            run.reset_mock()
            manager.restart()
            assert [call.args[0] for call in run.call_args_list] == [
                ["systemctl", "--user", "restart", DISPLAY_SPEC.systemd_unit]
            ]
            manager.uninstall()
        assert not (home / "Applications").exists()
