"""The services find their programs where Homebrew links them, and keep them."""

from __future__ import annotations

import dataclasses
import plistlib
import shutil
from pathlib import Path
from typing import Self, final
from unittest.mock import patch

import pytest

from punt_lux.service import DISPLAY_SPEC, HUB_SPEC, DisplayServiceManager
from punt_lux.service.terminal_service import TerminalService
from punt_service import ServiceSpec
from punt_service._backend_launchd import LaunchdBackend
from punt_service._backend_systemd import SystemdBackend
from tests.service._fake_launchd import FakeLaunchd

_PROGRAMS = ("luxd-hub", "luxd-display", "luxd-pty")


@final
class Homebrew:
    """A Homebrew prefix with Lux in it, linked as ``brew install`` links a formula."""

    __slots__ = ("_prefix",)
    _prefix: Path

    def __new__(cls, prefix: Path) -> Self:
        self = super().__new__(cls)
        self._prefix = prefix
        (prefix / "bin").mkdir(parents=True)
        shared_python = prefix / "opt/python@3.13/bin"
        shared_python.mkdir(parents=True)
        (shared_python / "python3.13").touch()
        return self

    @property
    def programs(self) -> Path:
        """The folder Homebrew puts on the PATH."""
        return self._prefix / "bin"

    @property
    def python(self) -> Path:
        """The Python of Lux's environment, by a path an upgrade keeps."""
        return self._prefix / "opt/lux/libexec/bin/python"

    def version_programs(self, version: str) -> Path:
        """The folder of one version's own links."""
        return self._cellar / version / "bin"

    def install(self, version: str) -> None:
        """Lay out ``version`` and point the shared links at it."""
        environment = self._cellar / version / "libexec/bin"
        environment.mkdir(parents=True)
        shared_python = Path("../../../../../opt/python@3.13/bin/python3.13")
        (environment / "python").symlink_to(shared_python)
        self.version_programs(version).mkdir()
        self._link(self._prefix / "opt/lux", Path("../Cellar/lux") / version)
        for name in _PROGRAMS:
            (environment / name).touch(mode=0o755)
            own = self.version_programs(version) / name
            own.symlink_to(Path("../libexec/bin") / name)
            target = Path("../Cellar/lux") / version / "bin" / name
            self._link(self.programs / name, target)

    def upgrade(self, old: str, new: str) -> None:
        """Install ``new`` and delete ``old``, as ``brew upgrade`` does."""
        self.install(new)
        shutil.rmtree(self._cellar / old)

    @property
    def _cellar(self) -> Path:
        return self._prefix / "Cellar/lux"

    @staticmethod
    def _link(link: Path, target: Path) -> None:
        link.unlink(missing_ok=True)
        link.symlink_to(target)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    return home


@pytest.fixture
def brew(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Homebrew:
    brew = Homebrew(tmp_path / "homebrew")
    brew.install("0.42.0")
    monkeypatch.setenv("PATH", str(brew.programs))
    return brew


_EVERY_SPEC = pytest.mark.parametrize(
    "spec",
    [HUB_SPEC, DISPLAY_SPEC, TerminalService._SPEC],
    ids=lambda spec: spec.binary_name,
)


@_EVERY_SPEC
def test_launchd_starts_the_program_homebrew_linked(
    home: Path, brew: Homebrew, spec: ServiceSpec
) -> None:
    with FakeLaunchd().patched(home):
        backend = LaunchdBackend(spec)
        backend.install()
    plist = plistlib.loads(backend.config_path().read_bytes())
    assert plist["ProgramArguments"] == [
        str(brew.programs / spec.binary_name),
        *spec.extra_args,
    ]


@_EVERY_SPEC
def test_systemd_starts_the_program_homebrew_linked(
    home: Path, brew: Homebrew, spec: ServiceSpec
) -> None:
    with patch("pathlib.Path.home", return_value=home):
        unit = SystemdBackend(spec)._unit_content()
    assert f'ExecStart="{brew.programs / spec.binary_name}"' in unit


def test_every_path_recorded_for_the_app_survives_an_upgrade(
    home: Path, brew: Homebrew
) -> None:
    with FakeLaunchd().patched(home):
        message = DisplayServiceManager().install()
    path = home / "Library/LaunchAgents/com.punt-labs.luxd-display.plist"
    plist = plistlib.loads(path.read_bytes())
    assert "could not be put in place" not in message
    assert plist["ProgramArguments"] == [
        str(brew.python),
        str(brew.programs / "luxd-display"),
    ]
    brew.upgrade("0.42.0", "0.43.0")
    recorded = [plist["Program"], *plist["ProgramArguments"]]
    assert [Path(one).exists() for one in recorded] == [True, True, True]


def test_a_versioned_folder_on_the_path_is_not_recorded(
    home: Path, brew: Homebrew, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", str(brew.version_programs("0.42.0")))
    with patch("pathlib.Path.home", return_value=home):
        program = Path(DISPLAY_SPEC.resolve_exec_args()[0])
    brew.upgrade("0.42.0", "0.43.0")
    assert program.exists()


@pytest.mark.usefixtures("brew")
def test_local_bin_wins_over_a_copy_on_the_path(home: Path) -> None:
    environment = home / ".local/share/uv/tools/punt-lux/bin"
    links = home / ".local/bin"
    environment.mkdir(parents=True)
    links.mkdir(parents=True)
    for name in ("python", "luxd-display"):
        (environment / name).touch()
    (links / "luxd-display").symlink_to(environment / "luxd-display")
    spec = dataclasses.replace(DISPLAY_SPEC, launcher=home / "Lux")
    with patch("pathlib.Path.home", return_value=home):
        assert spec.resolve_exec_args() == [
            str(environment / "python"),
            str(links / "luxd-display"),
        ]


@_EVERY_SPEC
def test_a_program_in_neither_place_is_named_with_where_lux_looked(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, spec: ServiceSpec
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with (
        patch("pathlib.Path.home", return_value=home),
        pytest.raises(RuntimeError) as raised,
    ):
        spec.resolve_exec_args()
    assert str(raised.value) == (
        f"Cannot find {spec.binary_name} binary in {home / '.local/bin'} or on "
        "your PATH. If it is installed, add its folder to PATH and try again. "
        "If not, install it first."
    )
