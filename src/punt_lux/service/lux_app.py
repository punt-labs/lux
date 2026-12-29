"""The ``Lux.app`` that gives the Display its name and icon on macOS."""

from __future__ import annotations

import plistlib
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import ClassVar, Self, final
from xml.parsers.expat import ExpatError

__all__ = ["LuxApp", "LuxAppError"]

# Shipped without the ".app" name so that Spotlight finds only the installed one.
_PACKAGED = Path(__file__).parent.parent / "macos_app" / "Contents"
_LAUNCHER = Path("MacOS/Lux")


class LuxAppError(RuntimeError):
    """``Lux.app`` could not be put in place or removed; the message says why."""


@final
class LuxApp:
    """One user's installed copy of the app that the package carries."""

    BUNDLE_ID: ClassVar[str] = "com.punt-labs.luxd-display"

    __slots__ = ("_path",)
    _path: Path

    def __new__(cls, applications: Path) -> Self:
        """Name the app in the folder ``applications``, whether or not it exists."""
        self = super().__new__(cls)
        self._path = applications / "Lux.app"
        return self

    @property
    def launcher(self) -> Path:
        """The program launchd starts."""
        return self._contents / _LAUNCHER

    @property
    def matches_package(self) -> bool:
        """Whether the installed files are exactly the packaged ones."""
        return _files(self._contents) == _files(_PACKAGED)

    def put_in_place(self) -> None:
        """Install or update the app; leave it alone if it is already current.

        Raises:
            LuxAppError: The package has no app, the folder cannot be written, the
                copy is damaged, or another program has the name. Whatever was
                installed before is still there.
        """
        if not (_PACKAGED / _LAUNCHER).is_file():
            msg = "this copy of Lux has no app in it"
            raise LuxAppError(msg)
        try:
            if self._path.exists():
                self._require_ours()
                if self.matches_package:
                    return
            self._replace()
        except OSError as exc:
            raise LuxAppError(str(exc)) from exc

    def remove(self) -> None:
        """Delete the app if it is there and it is ours.

        Raises:
            LuxAppError: The app could not be deleted.
        """
        if not self._is_ours:
            return
        try:
            shutil.rmtree(self._path)
        except OSError as exc:
            raise LuxAppError(str(exc)) from exc

    @property
    def _contents(self) -> Path:
        return self._path / "Contents"

    @property
    def _is_ours(self) -> bool:
        """Whether the installed app says it is Lux; unreadable means no."""
        try:
            info: object = plistlib.loads((self._contents / "Info.plist").read_bytes())
        except (OSError, ValueError, ExpatError):
            return False
        match info:
            case {"CFBundleIdentifier": self.BUNDLE_ID}:
                return True
            case _:
                return False

    def _require_ours(self) -> None:
        if not self._is_ours:
            msg = f"{self._path} belongs to another program"
            raise LuxAppError(msg)

    def _replace(self) -> None:
        """Copy beside the target, check the copy, then swap it in by rename."""
        applications = self._path.parent
        applications.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(
            prefix=".Lux-", dir=applications, ignore_cleanup_errors=True
        ) as staging:
            new = Path(staging) / "new"
            shutil.copytree(_PACKAGED, new / "Contents")
            if _files(new / "Contents") != _files(_PACKAGED):
                msg = f"the copy made in {applications} is damaged"
                raise LuxAppError(msg)
            self._swap_in(new, Path(staging) / "old")

    def _swap_in(self, new: Path, old: Path) -> None:
        """Rename ``new`` into place, putting the present app back on failure."""
        replacing = self._path.exists()
        if replacing:
            self._path.rename(old)
        try:
            new.rename(self._path)
        except OSError:
            if replacing:
                old.rename(self._path)
            raise


def _files(contents: Path) -> dict[Path, tuple[bytes, bool]]:
    """Map each file under ``contents`` to its bytes and whether it can be run."""
    return {
        path.relative_to(contents): (
            path.read_bytes(),
            bool(path.stat().st_mode & 0o100),
        )
        for path in contents.rglob("*")
        if path.is_file()
    }
