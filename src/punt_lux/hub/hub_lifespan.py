"""Run Hub workers and telemetry for the ASGI application lifetime."""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.hub import hub_display, hub_lifecycle
from punt_lux.hub.display_workers import display_workers
from punt_lux.hub.lease_reap_sweep import LeaseReapSweep
from punt_lux.hub.peripherals import display_clients, peripherals
from punt_lux.hub.terminal_maintenance import TerminalMaintenance
from punt_lux.hub.terminal_tunnel import TerminalTunnel
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.kernel.usage import capture_usage
from punt_lux.wire.model.machine_name import MachineName, RememberedName

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from fastapi import FastAPI

    from punt_lux.hub.cross_host_link import CrossHostEndpoint
    from punt_lux.kernel.hub_paths import HubPaths


logger = logging.getLogger(__name__)

_NAME_FILE = "machine-name"


class _PeriodicSweep(Protocol):
    """A wait-sweep-repeat background task — ``ExpirySweep`` and ``LeaseReapSweep``."""

    async def run(self) -> None:
        """Run until cancelled."""
        ...


@asynccontextmanager
async def _periodic_sweep_running(
    sweep: _PeriodicSweep, *, name: str
) -> AsyncGenerator[asyncio.Task[None]]:
    """Run one periodic sweep for the block, cancelled and awaited on exit.

    A task that died with an exception re-raises it on await; that is logged
    and swallowed so the caller's own shutdown always continues.
    """
    task = asyncio.create_task(sweep.run())
    try:
        yield task
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except ProgrammerError:
            raise
        except Exception:
            logger.exception("%s sweep task failed before shutdown", name)


@final
class HubLifespan:
    """Own workers, telemetry and Hub runtime files."""

    __slots__ = ("_paths", "_published_pid", "_published_port", "_remote_display")
    _paths: HubPaths
    _published_pid: int
    _published_port: int
    _remote_display: CrossHostEndpoint | None

    def __new__(
        cls, paths: HubPaths, remote_display: CrossHostEndpoint | None = None
    ) -> Self:
        self = super().__new__(cls)
        self._paths = paths
        self._published_pid = 0
        self._published_port = 0
        self._remote_display = remote_display
        return self

    def record_listening(self, port: int) -> int:
        """Publish the bound port and process ID, then return the process ID.

        A running Hub that has published keeps its files, except from the Hub on
        the default port: clients go on reaching it, and this one serves only
        those told its port.
        """
        self._paths.prepare()
        with TerminalMaintenance.publication(self._paths.dir):
            return self._publish(port)

    def _publish(self, port: int) -> int:
        pid = os.getpid()
        if (other := self._paths.other_hub(port)) is not None:
            logger.warning(
                "another Hub is running (pid %d, port %d), so this one serves port "
                "%d and publishes nothing; stop that one and restart this one",
                other.pid,
                other.port,
                port,
            )
            return pid
        port_path = self._paths.port_path
        TerminalMaintenance.publish(self._paths.dir)
        try:
            port_path.write_text(str(port))
            self._paths.pid_path.write_text(str(pid))
        except OSError:
            # The publication lock still excludes any successor here.
            TerminalMaintenance.retire(self._paths.dir)
            if self._paths.read_port() == port:
                self._remove_port_file()
            raise
        logger.info("Wrote port file: %s (port %d)", port_path, port)
        self._published_port = port
        self._published_pid = pid
        return pid

    @asynccontextmanager
    async def run(self, _app: FastAPI) -> AsyncGenerator[None]:
        """Stop workers and flush telemetry before uvicorn replays a signal."""
        with capture_usage():
            async with self._workers():
                yield

    @asynccontextmanager
    async def _workers(self) -> AsyncGenerator[None]:
        remote = self._remote_display
        if remote is not None:
            display_clients.use_remote(remote.scene_dialer("lux-mcp"))
        tunnel = TerminalTunnel.for_hub(
            self._paths, None if remote is None else remote.terminal_dialer()
        )
        self._start_name_lookup()
        peripherals.start()
        expiry = display_workers.expiry(hub_display.frames)
        lease_reap = LeaseReapSweep(hub_lifecycle)
        try:
            # Both sweeps are cancelled and awaited on exit, before the
            # replicator stops; the lease reap has no dependency on it, so
            # the two nest in either order.
            async with (
                tunnel.running(),
                _periodic_sweep_running(expiry, name="frame-expiry"),
                _periodic_sweep_running(lease_reap, name="lease-reap"),
            ):
                yield
        finally:
            peripherals.stop()
            self._remove_runtime_files()

    def _start_name_lookup(self) -> None:
        """Hold the stored name, then look the current one up without waiting."""
        self._paths.prepare()
        memory = RememberedName(self._paths.dir / _NAME_FILE)
        recalled = MachineName.recall(memory)
        # A lookup can take seconds. A daemon thread: neither shutdown nor process
        # exit waits for it.
        threading.Thread(
            target=self._look_up_name,
            args=(memory, recalled),
            name="hub-machine-name",
            daemon=True,
        ).start()

    @staticmethod
    def _look_up_name(memory: RememberedName, recalled: str) -> None:
        try:
            MachineName.learn(memory, recalled)
        except (OSError, ValueError):  # nothing new held; a later caller retries
            logger.exception("machine name lookup failed at Hub start")

    def _remove_runtime_files(self) -> None:
        if not self._published_pid:
            return
        try:
            with TerminalMaintenance.publication(self._paths.dir):
                self._retire_publication()
        except FileNotFoundError:
            pass  # The runtime directory has already gone away.
        self._published_port = 0
        self._published_pid = 0

    def _retire_publication(self) -> None:
        # A successor can bind the same port before this Hub finishes stopping.
        if (
            self._paths.pid_file.recorded_pid() != self._published_pid
            or self._paths.read_port() != self._published_port
        ):
            return
        TerminalMaintenance.retire(self._paths.dir)
        self._remove_port_file()
        self._paths.pid_path.unlink(missing_ok=True)

    def _remove_port_file(self) -> None:
        port_path = self._paths.port_path
        try:
            port_path.unlink(missing_ok=True)
            logger.info("Removed port file: %s", port_path)
        except OSError:
            logger.warning("Could not remove port file: %s", port_path)
