"""The login service of the Files daemon, and the person's choice about it."""

from __future__ import annotations

import asyncio
import logging
from typing import ClassVar, Self, final

from punt_lux.client.end_server import EndServer
from punt_lux.kernel.enabled_checkouts import EnabledCheckouts
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_service import (
    NoPidRecord,
    ServiceActionFailedError,
    ServiceManager,
    ServiceSpec,
)

from .browser_state import BrowserState
from .files_choice import FilesChoice
from .files_hub import FilesHub
from .repository_browser import RepositoryBrowser

__all__ = ["FilesService"]

logger = logging.getLogger(__name__)

_TURN_ON = "Run `lux-files install` to turn it on."
# A running Hub drops an owned frame 300 s after its owner's connection closes.
_LEFT_SHOWING = (
    "so Files frames may still be showing. A running Lux removes them about "
    "5 minutes after Files stops. Or, once Lux is up, run `lux-files uninstall` "
    "again."
)


@final
class FilesService(ServiceManager):
    """Supervise ``lux-files run`` as ``luxd-pty`` is supervised.

    It has no port and so no pid record.
    """

    _SPEC: ClassVar[ServiceSpec] = ServiceSpec(
        display_name="lux-files",
        launchd_label="com.punt-labs.lux-files",
        systemd_unit="lux-files",
        systemd_description="Lux repository browser",
        binary_name="lux-files",
        extra_args=("run",),
        cli_verb="",
        process_name="lux-files",
        cli_name="lux-files",
        log_path="~/.punt-labs/lux/logs/lux.log",
    )

    _home: LuxHome
    __slots__ = ("_home",)

    def __new__(cls, home: LuxHome) -> Self:
        """Keep the choice, and find the checkouts, under ``home``."""
        self = super().__new__(cls, record=NoPidRecord())
        self._home = home
        return self

    def install(self) -> str:
        """Register and start Files, taking the installed build, and remember it.

        Raises:
            ServiceActionFailedError: Files did not start, or an earlier
                uninstall could not be forgotten.
        """
        try:
            FilesChoice(self._home).turn_on()
        except OSError as error:
            unsaved = f"Could not forget the earlier uninstall: {error}"
        else:
            unsaved = ""
        said = self._register()
        if unsaved:
            msg = f"{said}\n{unsaved}"
            raise ServiceActionFailedError(msg)
        return said

    def upgrade(self) -> str:
        """Do what an installer may: install, unless the person uninstalled Files."""
        if FilesChoice(self._home).is_off:
            return f"lux-files stays off: you uninstalled it. {_TURN_ON}"
        return self._register()

    def uninstall(self) -> str:
        """Stop Files, remove its menu entries and frames, and remember the choice.

        It stays off now even when the choice cannot be saved.

        Raises:
            ServiceActionFailedError: Files still runs, or the choice was not saved.
        """
        try:
            FilesChoice(self._home).turn_off()
        except OSError as error:
            unsaved = (
                f"Could not save your choice, so an upgrade may bring it back: {error}"
            )
        else:
            unsaved = ""
        super().uninstall()
        if self.is_active:
            msg = f"{self.spec.failure_message('stop')} {unsaved}".strip()
            raise ServiceActionFailedError(msg)
        said = f"lux-files uninstalled; it stays off. {_TURN_ON}\n{self._withdraw()}"
        if unsaved:
            msg = f"{said}\n{unsaved}"
            raise ServiceActionFailedError(msg)
        return said

    def restart(self) -> str:
        """Take the installed build if Files runs; never start a stopped one."""
        if not self.is_active:
            return "lux-files is not running; nothing restarted."
        return super().restart()

    def status(self) -> str:
        """Say whether Files runs, if not why, and what it has to show."""
        return f"{self._running()}\n{self._repositories()}"

    def _running(self) -> str:
        if self.is_active:
            return "lux-files is running."
        if FilesChoice(self._home).is_off:
            return f"lux-files is off: you uninstalled it. {_TURN_ON}"
        if self._backend.config_path().exists():
            return "lux-files is installed but not running. Run `lux-files install`."
        return f"lux-files is not installed. {_TURN_ON}"

    def _repositories(self) -> str:
        try:
            listed = EnabledCheckouts(self._home).current().known
        except OSError as error:
            return f"Its list of repositories cannot be read: {error}"
        if not listed:
            return self._opened_folders()
        count = len(listed)
        return f"It knows {count} {'repository' if count == 1 else 'repositories'}."

    def _opened_folders(self) -> str:
        """Say what there is to show when no repository is enabled."""
        try:
            count = len(BrowserState(self._home).opened())
        except OSError as error:
            return f"Its list of opened folders cannot be read: {error}"
        if count == 0:
            return (
                "It knows no repositories yet. One is added when a Claude Code "
                "session starts in a repository where Lux is enabled, when an "
                "OpenCode session there connects to Lux, when a tool's panel runs "
                "there, or when you run `lux enable` there."
            )
        return f"It knows {count} opened {'folder' if count == 1 else 'folders'}."

    def _register(self) -> str:
        was_running = self.is_active
        said = super().install()
        if was_running:
            # launchd leaves a job with an unchanged plist on its old code.
            super().restart()
        if not self.is_active:
            msg = self.spec.failure_message("start")
            raise ServiceActionFailedError(msg)
        return said

    def _withdraw(self) -> str:
        """Ask the Hub to drop what Files put there; say what happened."""
        try:
            listed = EnabledCheckouts(self._home).current().known
        except OSError:  # the Hub's own list of frames still says what to remove
            logger.debug("Checkout list not read", exc_info=True)
            listed = ()
        roots = {one.root for one in listed}
        try:  # an opened folder has an entry, with or without a frame
            roots |= BrowserState(self._home).opened()
        except OSError:
            logger.debug("Opened folders not read", exc_info=True)
        known = {RepositoryBrowser.scene_id_for(root) for root in roots}
        try:
            asyncio.run(FilesHub(EndServer(self._ignore_end)).withdraw(known))
        except OSError:
            logger.debug("Lux not reached", exc_info=True)
            return f"Could not reach Lux, {_LEFT_SHOWING}"
        except (ValueError, RuntimeError):
            logger.debug("Files entries and frames not removed", exc_info=True)
            return f"Lux would not remove them, {_LEFT_SHOWING}"
        return "Removed its menu entries and frames."

    @staticmethod
    async def _ignore_end(_frame_id: str, _generation: FrameGeneration) -> None:
        """Nothing is remembered of a close while Files is being removed."""
