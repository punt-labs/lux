"""Lux daemon specifications and product-owned migration policy."""

from __future__ import annotations

import dataclasses
import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Self, final

import punt_service
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.service._binary_sweep_disk import DiskBinaryLegacySweep
from punt_lux.service._display_pid_record import DisplayPidRecord
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.service.lux_app import LuxApp, LuxAppError
from punt_lux.service.service_spec import DISPLAY_SPEC, HUB_SPEC

if TYPE_CHECKING:
    from collections.abc import Callable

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
    """Supervise the Lux Display with Lux's legacy uv-tool ownership policy.

    On macOS launchd starts it through ``Lux.app``, which this keeps in place.
    Without the app the Display still runs, under Python's name and icon.
    """

    __slots__ = ("_app",)
    _SPEC: ClassVar[punt_service.ServiceSpec] = DISPLAY_SPEC
    _app: LuxApp

    def __new__(cls) -> Self:
        self = super().__new__(
            cls,
            record=DisplayPidRecord(DisplayPaths()),
            binary_sweep=DiskBinaryLegacySweep(cls._SPEC),
        )
        self._app = LuxApp(Path.home() / "Applications")
        return self

    def install(self) -> str:
        """Install the Display service, saying so if it has to run without its app."""
        notes = self._use_app()
        return os.linesep.join([super().install(), *notes])

    def uninstall(self) -> str:
        """Remove the Display service, then its app."""
        message = super().uninstall()
        if not _runs_as_app():
            return message
        try:
            self._app.remove()
        except LuxAppError as exc:
            logger.warning("Lux.app could not be deleted: %s", exc)
            note = f"Lux.app could not be deleted ({exc}). Move it to the Trash."
            return os.linesep.join([message, note])
        return message

    def stop(self) -> str:
        """Stop the Display service, then record that the stop was requested.

        No pid is logged: the pid file outlives a Display that died by a signal,
        so it cannot say which process the stop ended.
        """
        message = super().stop()
        logger.info("Display service stop requested")
        return message

    def start(self) -> str:
        """Start the installed Display service, putting its app back if it is gone."""
        return self._run_current(super().start, "started")

    def restart(self) -> str:
        """Restart the Display service, then record that the restart was requested."""
        message = self._run_current(super().restart, "restarted")
        logger.info("Display service restart requested")
        return message

    def _run_current(self, run: Callable[[], str], outcome: str) -> str:
        """Bring the app and the plist up to date, then have the Display run.

        On macOS loading a changed plist already starts the Display, so ``run`` is
        called only when the loaded one is current.
        """
        self._require_installed()
        notes = self._use_app()
        if _runs_as_app() and not self._backend.install():
            message = f"{self._SPEC.display_name} {outcome}."
        else:
            message = run()
        return os.linesep.join([message, *notes])

    def _use_app(self) -> list[str]:
        """Have launchd start the app if it can be used, else the bare command.

        Returns:
            What to tell the user: nothing, or that the app is not in use and why.
        """
        if not _runs_as_app():
            return []
        spec = dataclasses.replace(self._SPEC, launcher=self._app.launcher)
        try:
            spec.resolve_exec_args()
            self._app.put_in_place()
        except RuntimeError as exc:
            logger.warning("The Display runs without Lux.app: %s", exc)
            self._supervise_as(self._SPEC)
            note = (
                f"Lux.app could not be put in place ({exc}). "
                "Lux still opens, but the Dock calls it python."
            )
            return [note]
        self._supervise_as(spec)
        return []


def _runs_as_app() -> bool:
    """Whether this platform starts the Display through ``Lux.app``."""
    return punt_service.detect_platform() == "macos"
