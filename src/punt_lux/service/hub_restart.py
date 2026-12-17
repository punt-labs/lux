"""HubRestart — restart luxd through its service supervisor.

Restarting the Hub is one supervisor call: the service manager (launchd or
systemd) kills and respawns luxd atomically. The restart is complete when
the pid recorded in ``hub.pid`` has *changed* and that process is alive.
luxd writes ``hub.pid`` only after uvicorn has bound its port, so a new
recorded pid already witnesses "port is up". ``pgrep`` only confirms that
the recorded pid was not reused by another program; it never chooses the
process, so a stray luxd-hub (a demo stack, another checkout) cannot change
the verdict.

Failure is raised as :class:`HubRestartError` with the reason already
worded for a human.
"""

from __future__ import annotations

from subprocess import TimeoutExpired
from typing import TYPE_CHECKING, Self, final

from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.service import HUB_SPEC, HubServiceManager
from punt_lux.service._restart_readiness import RestartReadiness
from punt_service import (
    ServiceActionFailedError,
    ServiceNotInstalledError,
    ServiceProcess,
    ServiceSpec,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

__all__ = ["HubRestart", "HubRestartError"]

# Thirty seconds spans a cold start on a fresh install: importing the
# ``[display]`` extras (imgui-bundle at ~66 MB, numpy, Pillow) plus the
# service manager's respawn and uvicorn's port bind routinely takes
# 15-25s on a warm laptop and longer on a loaded CI runner. Ten seconds
# was tight enough to false-alarm during ``install.sh``.
_POLL_SECONDS = 0.5
_WAIT_SECONDS = 30.0


class HubRestartError(RuntimeError):
    """A restart could not be completed; the message names what went wrong."""


@final
class HubRestart:
    """Restart luxd via its supervisor and wait for both pid and port."""

    _spec: ServiceSpec
    _manager: HubServiceManager
    _paths: HubPaths
    _process: ServiceProcess
    __slots__ = ("_manager", "_paths", "_process", "_spec")

    def __new__(
        cls,
        spec: ServiceSpec | None = None,
        manager: HubServiceManager | None = None,
        paths: HubPaths | None = None,
    ) -> Self:
        """Configure the dependencies used to restart the Hub."""
        self = super().__new__(cls)
        self._spec = spec if spec is not None else HUB_SPEC
        self._manager = manager if manager is not None else HubServiceManager()
        self._paths = paths if paths is not None else HubPaths()
        self._process = ServiceProcess(self._spec.process_name, self._paths.pid_file)
        return self

    def run(self) -> str:
        """Restart luxd and return the line describing the Hub that came back."""
        before = self._pid()
        try:
            self._manager.restart()
        except (ServiceActionFailedError, ServiceNotInstalledError) as exc:
            raise HubRestartError(str(exc)) from exc
        return self._await_ready(before)

    def _pid(self) -> int | None:
        try:
            return self._process.pid()
        except TimeoutExpired as error:
            raise HubRestartError(str(error)) from error

    def _await_ready(self, before: int | None) -> str:
        """Wait for a new recorded pid that is alive, and describe it.

        ``hub.pid`` is written only after luxd binds its port, so a recorded
        pid that differs from ``before`` and is alive means the Hub is up.
        On timeout the message carries the last thing observed.
        """
        for _ in self._polls():
            pid = self._pid()
            if pid is None or pid == before:
                continue
            if not self._paths.is_running():
                continue
            port = self._paths.read_port()
            where = f"port {port}" if port is not None else "port file not yet written"
            return f"luxd restarted (pid {pid}, {where})"
        seen = self._process.last_observation.summary()
        msg = (
            f"luxd did not come back within {_WAIT_SECONDS:.0f}s "
            f"(was pid {before}; last seen: {seen})"
        )
        RestartReadiness.failure(self._spec, msg)
        raise HubRestartError(msg)

    @staticmethod
    def _polls() -> Iterator[None]:
        """Yield the bounded sequence of restart poll delays."""
        return RestartReadiness.polls(_WAIT_SECONDS, _POLL_SECONDS)
