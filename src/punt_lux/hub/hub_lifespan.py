"""Run Hub workers and telemetry for the ASGI application lifetime."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.hub import hub_display, hub_lifecycle
from punt_lux.hub.display_workers import display_workers
from punt_lux.hub.expiry_sweep import ExpirySweep
from punt_lux.hub.lease_reap_sweep import LeaseReapSweep
from punt_lux.hub.peripherals import peripherals
from punt_lux.hub.terminal_relay import RelayConfig, TerminalRelay
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.kernel.usage import capture_usage

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from fastapi import FastAPI

    from punt_lux.kernel.hub_paths import HubPaths


logger = logging.getLogger(__name__)


def _spike_stats_dump(relays: list[TerminalRelay]) -> None:
    """SPIKE: write relay counters plus Hub RSS/CPU to a file every 0.5 s."""
    path = os.environ.get("LUX_SPIKE_RELAY_STATS")
    if not path:
        return

    async def loop() -> None:
        import time

        while True:
            cpu = time.process_time()
            rss = 0
            with open("/proc/self/statm") as f:
                rss = int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
            st = [r.stats for r in relays]
            line = (
                f"{time.time():.3f} {cpu:.3f} {rss} {sum(x.live for x in st)} "
                f"{sum(x.bytes_up for x in st)} {sum(x.bytes_down for x in st)} "
                f"{max(x.max_buffered for x in st)}\n"
            )
            with open(path, "a") as out:
                out.write(line)
            await asyncio.sleep(0.5)

    asyncio.get_running_loop().create_task(loop())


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

    __slots__ = ("_paths",)
    _paths: HubPaths

    def __new__(cls, paths: HubPaths) -> Self:
        self = super().__new__(cls)
        self._paths = paths
        return self

    def record_listening(self, port: int) -> int:
        """Publish the bound port and process ID, then return the process ID."""
        self._paths.prepare()
        port_path = self._paths.port_path
        port_path.write_text(str(port))
        logger.info("Wrote port file: %s (port %d)", port_path, port)
        pid = os.getpid()
        self._paths.pid_path.write_text(str(pid))
        return pid

    @asynccontextmanager
    async def run(self, _app: FastAPI) -> AsyncGenerator[None]:
        """Stop workers and flush telemetry before uvicorn replays a signal."""
        with capture_usage():
            async with self._workers():
                yield

    @asynccontextmanager
    async def _workers(self) -> AsyncGenerator[None]:
        peripherals.start()
        expiry = ExpirySweep(hub_display.frames, display_workers.replicator)
        lease_reap = LeaseReapSweep(hub_lifecycle)
        spike_config = RelayConfig.from_env()  # SPIKE: env-gated, throwaway
        spike_relay = TerminalRelay(spike_config) if spike_config else None
        blast_config = RelayConfig.from_env("LUX_SPIKE_BLAST")  # synthetic upstream
        blast_relay = TerminalRelay(blast_config) if blast_config else None
        if blast_relay is not None:
            await blast_relay.start()
        if spike_relay is not None:
            await spike_relay.start()
        _spike_stats_dump([r for r in (spike_relay, blast_relay) if r is not None])
        try:
            # Both sweeps are cancelled and awaited on exit, before the
            # replicator stops; the lease reap has no dependency on it, so
            # the two nest in either order.
            async with (
                _periodic_sweep_running(expiry, name="frame-expiry"),
                _periodic_sweep_running(lease_reap, name="lease-reap"),
            ):
                yield
        finally:
            if spike_relay is not None:
                await spike_relay.stop()
            if blast_relay is not None:
                await blast_relay.stop()
            peripherals.stop()
            self._remove_port_file()
            self._paths.pid_path.unlink(missing_ok=True)

    def _remove_port_file(self) -> None:
        port_path = self._paths.port_path
        try:
            port_path.unlink(missing_ok=True)
            logger.info("Removed port file: %s", port_path)
        except OSError:
            logger.warning("Could not remove port file: %s", port_path)
