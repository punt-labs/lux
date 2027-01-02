"""``lux-files install``, ``restart``, ``uninstall`` and the installer's upgrade."""

from __future__ import annotations

import sys
import tempfile
from collections.abc import Generator
from pathlib import Path

import pytest

from tests.files.rig import FilesRig, FilesRoom
from tests.files.supervisor_rig import SupervisorRig
from tests.live_luxd import running_luxd, until

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="the rig stands in for systemd"
)


@pytest.fixture
def home() -> Generator[Path]:
    with tempfile.TemporaryDirectory(prefix="lxf-", dir="/tmp") as directory:
        yield Path(directory)


@pytest.fixture
def supervisor(home: Path) -> Generator[SupervisorRig]:
    rig = SupervisorRig(home)
    try:
        yield rig
    finally:
        rig.stop()


def _unit(home: Path) -> Path:
    return home / ".config/systemd/user/lux-files.service"


def test_install_restart_and_uninstall_against_a_running_hub(home: Path) -> None:
    with running_luxd() as port, FilesRoom.placed():
        files = FilesRig(home, port)
        files.enable()
        supervisor = SupervisorRig(home)
        try:
            said = supervisor.run("install")
            assert said.returncode == 0, said.stderr
            assert "lux-files running." in said.stdout
            assert _unit(home).exists()
            files.wait_for_entry()
            files.choose_entry()
            until(lambda: files.scene() is not None)

            supervisor.install_build("second")
            said = supervisor.run("restart")
            assert said.returncode == 0, said.stderr
            assert said.stdout == "lux-files restarted.\n"
            until(lambda: supervisor.builds_run[-1] == "second")
            files.wait_for_entry()
            assert files.scene() is not None

            said = supervisor.run("uninstall")
            assert said.returncode == 0, said.stderr
            assert "stays off" in said.stdout
            assert not supervisor.is_running
            assert not _unit(home).exists()
            assert not files.has_entry()
            assert files.scene() is None
        finally:
            supervisor.stop()


def test_an_upgrade_leaves_an_uninstalled_files_off_until_install(
    home: Path, supervisor: SupervisorRig
) -> None:
    assert supervisor.run("upgrade").returncode == 0
    until(lambda: supervisor.is_running)
    assert supervisor.run("uninstall").returncode == 0

    said = supervisor.run("upgrade")
    assert said.returncode == 0, said.stderr
    assert "Run `lux-files install` to turn it on." in said.stdout
    assert not supervisor.is_running
    assert not _unit(home).exists()

    assert supervisor.run("install").returncode == 0
    assert supervisor.run("uninstall").returncode == 0
    assert supervisor.run("install").returncode == 0
    supervisor.stop()
    assert supervisor.run("upgrade").returncode == 0
    until(lambda: supervisor.is_running)


def test_an_upgrade_of_a_running_files_takes_the_new_build(
    supervisor: SupervisorRig,
) -> None:
    assert supervisor.run("install").returncode == 0
    until(lambda: supervisor.builds_run[-1:] == ["first"])
    supervisor.install_build("second")

    assert supervisor.run("upgrade").returncode == 0

    until(lambda: supervisor.builds_run[-1] == "second")


def test_restart_never_starts_a_stopped_files(supervisor: SupervisorRig) -> None:
    said = supervisor.run("restart")

    assert said.returncode == 0, said.stderr
    assert "not running" in said.stdout
    assert not supervisor.is_running


def test_status_says_what_state_files_is_in(supervisor: SupervisorRig) -> None:
    assert "not installed" in supervisor.run("status").stdout
    supervisor.run("install")
    assert supervisor.run("status").stdout.startswith("lux-files is running.\n")
    supervisor.stop()
    assert "installed but not running" in supervisor.run("status").stdout
    supervisor.run("uninstall")
    assert "off" in supervisor.run("status").stdout


def test_uninstall_stops_files_even_when_the_choice_cannot_be_saved(
    home: Path, supervisor: SupervisorRig
) -> None:
    assert supervisor.run("install").returncode == 0
    (home / ".punt-labs/lux").mkdir(parents=True, exist_ok=True)
    (home / ".punt-labs/lux/files.off").symlink_to(home / "no-such-folder/off")

    said = supervisor.run("uninstall")

    assert said.returncode == 1
    assert "an upgrade may bring it back" in said.stderr
    assert not supervisor.is_running
    assert not _unit(home).exists()


def test_a_start_that_fails_is_reported_without_a_traceback(
    supervisor: SupervisorRig,
) -> None:
    supervisor.break_starting()

    said = supervisor.run("install")

    assert said.returncode == 1
    assert "lux-files could not be installed" in said.stderr
    assert "Traceback" not in said.stderr
    assert "returned non-zero" not in said.stderr
    assert "[" not in said.stderr
    assert "systemctl would not enable it" in said.stderr
    assert "run `lux-files install` again" in said.stderr


def test_help_keeps_the_installers_verb_to_itself(
    supervisor: SupervisorRig,
) -> None:
    said = supervisor.run("--help")

    assert "uninstall" in said.stdout
    assert "upgrade" not in said.stdout
    assert supervisor.run("upgrade").returncode == 0


def test_uninstall_without_a_hub_can_be_finished_later(home: Path) -> None:
    with running_luxd() as port, FilesRoom.placed():
        files = FilesRig(home, port)
        files.enable()
        supervisor = SupervisorRig(home)
        try:
            assert supervisor.run("install").returncode == 0
            files.choose_entry()
            until(lambda: files.scene() is not None)
            port_file = home / ".punt-labs/lux/hub.port"
            port_file.write_text("9")  # nothing listens there

            said = supervisor.run("uninstall")
            assert said.returncode == 0, said.stderr
            assert "run `lux-files uninstall` again" in said.stdout
            assert "about 5 minutes" in said.stdout

            port_file.write_text(str(port))
            said = supervisor.run("uninstall")
            assert said.returncode == 0, said.stderr
            assert "Removed its menu entries and frames." in said.stdout
            assert not files.has_entry()
            assert files.scene() is None
        finally:
            supervisor.stop()


def test_files_waits_for_a_hub_that_is_not_up_yet(
    home: Path, supervisor: SupervisorRig
) -> None:
    files = FilesRig(home)
    files.enable()
    assert supervisor.run("install").returncode == 0

    with running_luxd() as port, FilesRoom.placed():
        assert supervisor.is_running
        files.join(port)
        files.wait_for_entry()


def test_status_counts_repositories_or_says_how_one_gets_added(
    home: Path, supervisor: SupervisorRig
) -> None:
    files = FilesRig(home)
    said = supervisor.run("status").stdout
    assert "It knows no repositories yet." in said
    assert "run `lux enable` there" in said

    files.enable()
    assert "It knows 1 repository.\n" in supervisor.run("status").stdout

    files.enable_another("second")
    assert "It knows 2 repositories.\n" in supervisor.run("status").stdout


@pytest.mark.parametrize("damage", ["not json", None])
def test_uninstall_with_a_bad_checkout_list_still_reaches_the_hub(
    home: Path, damage: str | None
) -> None:
    with running_luxd() as port, FilesRoom.placed():
        files = FilesRig(home, port)
        files.enable()
        supervisor = SupervisorRig(home)
        try:
            assert supervisor.run("install").returncode == 0
            files.choose_entry()
            until(lambda: files.scene() is not None)
            listed = home / ".punt-labs/lux/checkouts.json"
            listed.unlink()
            if damage is None:
                listed.mkdir()  # reading a directory fails as any I/O error would
            else:
                listed.write_text(damage)

            said = supervisor.run("uninstall")

            assert said.returncode == 0, said.stderr
            assert "Could not reach Lux" not in said.stdout
            assert "Removed its menu entries and frames." in said.stdout
            assert files.scene() is None
        finally:
            supervisor.stop()
