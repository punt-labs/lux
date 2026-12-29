"""ServiceSpec — a service's identity across supervisors and its command line.

Names the launchd label, systemd unit, binary, and args for one
managed service.
"""

from __future__ import annotations

import logging
import shutil
import signal
from dataclasses import dataclass
from pathlib import Path
from typing import final

logger = logging.getLogger(__name__)

__all__ = ["ServiceSpec"]


@final
@dataclass(frozen=True, slots=True)
class ServiceSpec:
    """One service's launchd/systemd identity and its executable command."""

    display_name: str
    launchd_label: str
    systemd_unit: str
    systemd_description: str
    binary_name: str
    extra_args: tuple[str, ...]
    cli_verb: str
    process_name: str
    legacy_launchd_labels: tuple[str, ...] = ()
    legacy_systemd_units: tuple[str, ...] = ()
    legacy_binary_names: tuple[str, ...] = ()
    # None: no fixed port to guard.
    health_port: int | None = None
    # A clean exit is operator-initiated; restart crashes, never a clean stop.
    restart_on_crash_only: bool = False
    # systemd treats a death by SIGTERM or SIGHUP as a clean exit and does not
    # restart it; a signal listed here is restarted anyway. A manual stop is never
    # restarted.
    restart_after_signals: tuple[signal.Signals, ...] = ()
    cli_name: str = "service"
    log_path: str | None = None
    # A program launchd starts in place of the binary: it loads the binary's own
    # Python into its process, so macOS shows its app's name and icon. None: launchd
    # runs the binary itself.
    launcher: Path | None = None

    def failure_message(self, action: str) -> str:
        """Describe a failed supervisor action with optional product diagnostics."""
        message = f"{self.display_name} {action} failed."
        return (
            message
            if self.log_path is None
            else f"{message} See {self.log_path} for details."
        )

    def resolve_exec_args(self) -> list[str]:
        """Return the command line, by paths that an upgrade of the program keeps.

        With a launcher, the binary's Python comes first.

        Raises:
            RuntimeError: The binary is not installed, or has no Python beside it
                for the launcher to load.
        """
        binary = self._installed_binary()
        logger.info("%s binary: %s", self.display_name, binary)
        command = [str(binary), *self.extra_args]
        if self.launcher is None:
            return command
        return [str(self._python_beside(binary)), *command]

    def _installed_binary(self) -> Path:
        """Find the binary in ``~/.local/bin``, else on the PATH."""
        local_bin = Path.home() / ".local" / "bin"
        if (binary := local_bin / self.binary_name).exists():
            return binary
        if found := shutil.which(self.binary_name):
            return _kept_by_homebrew(Path(found).absolute())
        msg = (
            f"Cannot find {self.binary_name} binary in {local_bin} or on your PATH. "
            "If it is installed, add its folder to PATH and try again. "
            "If not, install it first."
        )
        raise RuntimeError(msg)

    @staticmethod
    def _python_beside(binary: Path) -> Path:
        """Return the Python of the environment ``binary`` is installed in."""
        python = _kept_by_homebrew(binary.resolve().parent / "python")
        if not python.exists():
            msg = f"no Python beside {binary.resolve()}"
            raise RuntimeError(msg)
        return python


def _kept_by_homebrew(path: Path) -> Path:
    """Return ``path`` by a name that ``brew upgrade`` keeps.

    An upgrade deletes ``<prefix>/Cellar/<formula>/<version>`` and points
    ``<prefix>/opt/<formula>`` at the new version. Other paths come back unchanged.
    """
    for version in path.parents:
        formula = version.parent
        if formula.parent.name == "Cellar":
            opt = formula.parent.with_name("opt")
            return opt / formula.name / path.relative_to(version)
    return path
