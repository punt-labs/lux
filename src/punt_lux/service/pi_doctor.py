"""Check the installed Pi package without loading extensions or starting a turn."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Self, final
from zipfile import BadZipFile

from pydantic import TypeAdapter

from punt_lux.installation.bundle import Bundle
from punt_lux.installation.host import Host
from punt_lux.installation.host_selection import HostSelection
from punt_lux.installation.transaction import Transaction
from punt_lux.service.doctor_checks import CheckReporter
from punt_lux.service.doctor_report import FAIL, OK

__all__ = ["PiDoctor"]


@final
class PiDoctor:
    """Verify native registration without exposing the package inventory."""

    _check: CheckReporter
    __slots__ = ("_check",)

    def __new__(cls, check: CheckReporter) -> Self:
        self = super().__new__(cls)
        self._check = check
        return self

    def report(self) -> None:
        """Require a registered, matching native extension, not just a CLI skill."""
        executable = shutil.which("pi")
        if not executable or not Path(executable).is_absolute():
            self._check(FAIL, "Pi CLI missing. Install Pi and check PATH.")
            return
        try:
            selection = HostSelection("pi", removing=False, automatic=False)
            target = Transaction(selection).verify_registration(Host("pi", executable))
            if self._skills_only(target):
                self._check(
                    FAIL, "Pi skills-only package. Run lux install --plugins pi."
                )
                return
            Bundle("pi").verify_installed(target)
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            RuntimeError,
            BadZipFile,
            subprocess.SubprocessError,
        ):
            self._check(
                FAIL, "Check pi list and lux install --plugins pi for this release."
            )
            return
        self._check(
            OK, "Pi native extension registered and verified against this release"
        )

    @staticmethod
    def _skills_only(target: Path) -> bool:
        manifest = target / "package.json"
        if manifest.is_symlink() or not manifest.is_file():
            raise ValueError("Invalid Pi manifest")
        mapping = TypeAdapter(dict[str, object])
        package = mapping.validate_json(manifest.read_bytes())
        config = mapping.validate_python(package.get("pi"))
        return bool(config.get("skills")) and not config.get("extensions")
