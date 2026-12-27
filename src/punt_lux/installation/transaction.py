"""Plan host changes and retain the previous registrations for rollback."""

from __future__ import annotations

import fcntl
import os
import shutil
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import ClassVar, Self

from punt_lux.installation.bundle import Bundle
from punt_lux.installation.host import Host

__all__ = ["Transaction"]


@dataclass(frozen=True, slots=True)
class _Change:
    host: Host
    receipt: Path
    previous: str
    target: str

    def _record(self, target: str) -> None:
        if not target:
            self.receipt.unlink(missing_ok=True)
            return
        with NamedTemporaryFile(dir=self.receipt.parent, mode="w", delete=False) as f:
            f.write(target)
        Path(f.name).replace(self.receipt)

    def _install(self, undo: ExitStack) -> None:
        if self.host.prepare_marketplace():
            undo.callback(self.host.undo_marketplace)
        undo.callback(self.host.remove, self.target)
        self.host.add(self.target)
        self.host.verify(self.target)

    def apply(self, undo: ExitStack) -> None:
        if self.previous == self.target:
            if self.target:
                # Older Lux installs used this same user-scope marketplace ID.
                # Upgrade through Claude without claiming ownership for removal.
                self.host.verify(self.target, upgrade=True)
            return
        if self.previous:
            self.host.remove(self.previous)
            undo.callback(self.host.add, self.previous)
        if self.target:
            self._install(undo)
        elif self.host.inventory(self.previous):
            raise RuntimeError(f"{self.host.name} still lists Lux")
        self._record(self.target)
        undo.callback(self._record, self.previous)


@dataclass(frozen=True, slots=True)
class Transaction:
    """A single install or selective removal in the current user's home."""

    selection: str
    removing: bool
    automatic: bool
    hosts: ClassVar[tuple[str, ...]] = ("claude", "pi", "opencode", "devin")

    @property
    def directory(self) -> Path:
        """Return Lux's private host receipt directory."""
        return Path.home() / ".local/share/punt-labs/lux/registrations"

    @classmethod
    def requested(
        cls, plugins: str | None, *, removing: bool, no_plugin: bool = False
    ) -> Self:
        """Resolve host defaults once before probing the environment."""
        legacy = os.getenv("LUX_NO_PLUGIN", "0")
        if legacy not in ("0", "1"):
            raise ValueError("Set LUX_NO_PLUGIN to 0 or 1")
        if no_plugin or legacy == "1":
            if plugins not in (None, "none"):
                raise ValueError("Conflicting plugin selections")
            return cls("none", removing, automatic=False)
        selection = plugins if plugins is not None else os.getenv("LUX_PLUGINS")
        return cls(selection or "", removing, selection is None)

    def _names(self) -> list[str]:
        selection = self.selection
        if selection == "none":
            return []
        if not self.automatic:
            return self._explicit(selection)
        if self.removing:
            return [name for name in self.hosts if (self.directory / name).is_file()]
        return [name for name in self.hosts if shutil.which(name)]

    def _explicit(self, selection: str) -> list[str]:
        names = selection.split(",")
        if len(set(names)) != len(names) or not set(names).issubset(self.hosts):
            raise ValueError("Expected unique hosts: claude,pi,opencode,devin or none")
        return names

    @staticmethod
    def _previous(receipt: Path, package: Bundle) -> str:
        if receipt.is_symlink():
            raise RuntimeError("Unsafe Lux receipt")
        old = receipt.read_text() if receipt.exists() else ""
        if old and not package.owns(old):
            raise RuntimeError(f"Invalid {package.host} receipt")
        return old

    def _require_safe_directory(self) -> None:
        if self.directory.is_symlink():
            raise RuntimeError("Unsafe Lux registration directory")

    def verify_registration(self, host: Host) -> Path:
        """Check a managed host receipt and its live inventory without writing."""
        self._require_safe_directory()
        package = Bundle(host.name)
        target = self._previous(self.directory / host.name, package)
        if not target or not host.inventory(target):
            raise RuntimeError("Missing Lux registration")
        return package.installed_directory(target)

    def _plan(self, host: Host) -> _Change:
        receipt = self.directory / host.name
        package = Bundle(host.name)
        old = self._previous(receipt, package)
        if self.removing:
            return _Change(host, receipt, old, "")
        target = package.target()
        present = host.inventory(old or target)
        if present and not old and host.name != "claude":
            raise RuntimeError(f"{host.name}: preserve manual Lux installation")
        return _Change(host, receipt, (old or target) if present else "", target)

    def _eligible(self, names: list[str]) -> str:
        if "devin" not in names:
            return ""
        executable = shutil.which("devin")
        if executable and Host("devin", str(Path(executable).absolute())).signed_in():
            return ""
        message = "Devin unavailable. Run devin auth login and retry."
        if not self.automatic:
            raise RuntimeError(message)
        names.remove("devin")
        return message + "\n"

    def _prepare(self, names: list[str]) -> str:
        notice = self._eligible(names)
        if not (self.removing and self.automatic):
            return notice
        for name in ("pi", "claude"):
            if name in names and not shutil.which(name):
                names.remove(name)
                notice += f"Kept {name} receipt. Restore its CLI and retry.\n"
        return notice

    def _host(self, name: str) -> Host:
        # Removing our discovery link needs only the verified local receipt.
        if self.removing and name == "opencode":
            return Host(name, "")
        executable = shutil.which(name)
        if not executable:
            raise RuntimeError(f"{name} is not installed")
        return Host(name, str(Path(executable).absolute()))

    def _changes(self, names: list[str]) -> list[_Change]:
        changes = [self._plan(self._host(name)) for name in names]
        # Claude's marketplace cannot roll a plugin back to an arbitrary pin.
        # Do its in-place update only after every reversible host succeeds.
        return sorted(changes, key=lambda change: change.host.name == "claude")

    def execute(self, *, dry_run: bool) -> str:
        """Validate every host before changing registrations; undo in reverse order."""
        names = self._names()
        notice = "Dry run: " if dry_run else self._prepare(names)
        description = notice + "plugins: " + (",".join(names) or "none")
        if not dry_run and names:
            self._apply(names)
        return description

    def _apply(self, names: list[str]) -> None:
        self._require_safe_directory()
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.directory.joinpath("lock").open("a") as lock, ExitStack() as undo:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for change in self._changes(names):
                change.apply(undo)
            undo.pop_all()
