"""Lux daemon specifications and product-owned migration policy."""

from __future__ import annotations

import logging
from typing import ClassVar, Self, final

import punt_service
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.service._binary_sweep_disk import DiskBinaryLegacySweep
from punt_lux.service._display_pid_record import DisplayPidRecord
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.service.service_spec import DISPLAY_SPEC, HUB_SPEC

__all__ = ["DISPLAY_SPEC", "HUB_SPEC", "DisplayServiceManager", "HubServiceManager"]

logger = logging.getLogger(__name__)


@final
class HubServiceManager(punt_service.ServiceManager):
    """Supervise the Lux Hub with Lux's legacy uv-tool ownership policy."""

    __slots__ = ()
    _SPEC: ClassVar[punt_service.ServiceSpec] = HUB_SPEC

    def __new__(cls) -> Self:
        return super().__new__(
            cls,
            record=HubPaths().pid_file,
            binary_sweep=DiskBinaryLegacySweep(cls._SPEC),
        )


@final
class DisplayServiceManager(punt_service.ServiceManager):
    """Supervise the Lux Display with Lux's legacy uv-tool ownership policy."""

    __slots__ = ()
    _SPEC: ClassVar[punt_service.ServiceSpec] = DISPLAY_SPEC

    def __new__(cls) -> Self:
        return super().__new__(
            cls,
            record=DisplayPidRecord(DisplayPaths()),
            binary_sweep=DiskBinaryLegacySweep(cls._SPEC),
        )

    def stop(self) -> str:
        """Stop the Display service, then record that the stop was requested.

        No pid is logged: the pid file outlives a Display that died by a signal,
        so it cannot say which process the stop ended.
        """
        message = super().stop()
        logger.info("Display service stop requested")
        return message

    def restart(self) -> str:
        """Restart the Display service, then record that the restart was requested."""
        message = super().restart()
        logger.info("Display service restart requested")
        return message
