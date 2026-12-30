"""Plan host changes and retain the previous registrations for rollback."""

from __future__ import annotations

import fcntl
import shutil
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from punt_lux.installation.bundle import Bundle
from punt_lux.installation.host import Host
from punt_lux.installation.host_selection import HostSelection
from punt_lux.installation.mcp_proxy import McpProxy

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

    def _upgrade(self) -> None:
        # Older Lux installs used this same user-scope marketplace ID. Upgrade
        # through Claude without claiming ownership for removal.
        if self.target:
            self.host.verify(self.target, upgrade=True)

    def _retire(self, undo: ExitStack) -> None:
        if self.previous:
            self.host.remove(self.previous)
            undo.callback(self.host.add, self.previous)

    def apply(self, undo: ExitStack) -> None:
        if self.previous == self.target:
            self._upgrade()
            return
        self._retire(undo)
        if self.target:
            self._install(undo)
        elif self.host.inventory(self.previous):
            raise RuntimeError(f"{self.host.name} still lists Lux")
        self._record(self.target)
        undo.callback(self._record, self.previous)


@dataclass(frozen=True, slots=True)
class Transaction:
    """A single install or selective removal in the current user's home."""

    selection: HostSelection

    @property
    def directory(self) -> Path:
        """Return Lux's private host receipt directory."""
        return Path.home() / ".local/share/punt-labs/lux/registrations"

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
        if self.selection.removing:
            return _Change(host, receipt, old, "")
        target = package.target()
        present = host.inventory(old or target)
        if present and not old and host.name != "claude":
            raise RuntimeError(f"{host.name}: preserve manual Lux installation")
        return _Change(host, receipt, (old or target) if present else "", target)

    def _host(self, name: str) -> Host:
        # Removing our discovery link needs only the verified local receipt.
        if self.selection.removing and name == "opencode":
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
        names = self.selection.names(self.directory)
        if dry_run:
            return "Dry run: " + self._listing(names)
        notice = self.selection.narrow(names)
        if names:
            self._apply(names)
        # After the registrations are kept: nothing about mcp-proxy undoes them.
        return notice + self._listing(names) + self._wake(names)

    @staticmethod
    def _listing(names: list[str]) -> str:
        return "plugins: " + (",".join(names) or "none")

    def _apply(self, names: list[str]) -> None:
        self._require_safe_directory()
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.directory.joinpath("lock").open("a") as lock, ExitStack() as undo:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for change in self._changes(names):
                change.apply(undo)
            undo.pop_all()

    def _wake(self, names: list[str]) -> str:
        if self.selection.removing or "claude" not in names:
            return ""
        said = McpProxy().ensure()
        return f"\n{said}" if said else ""
