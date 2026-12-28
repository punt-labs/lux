"""Learn the enabled repositories that the Hub's clients are working in."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Self, final

from punt_lux.kernel.enabled_checkouts import EnabledCheckouts
from punt_lux.kernel.programmer_error import ProgrammerError

from .files_hub import FilesHub
from .trouble_log import TroubleLog

__all__ = ["RepositoryDiscovery"]

logger = logging.getLogger(__name__)

# The Hub walks what every client owns to answer, and clients come and go far
# less often than the menu syncs. Half a minute is still soon enough to see a
# repository appear.
_ASK_SECONDS = 30.0


@final
class RepositoryDiscovery:
    """Add to the list each enabled repository a connected client reports."""

    _hub: FilesHub
    _checkouts: EnabledCheckouts
    _due: float  # monotonic time of the next question
    _asking: TroubleLog
    _learning: TroubleLog
    __slots__ = ("_asking", "_checkouts", "_due", "_hub", "_learning")

    def __new__(cls, hub: FilesHub, checkouts: EnabledCheckouts) -> Self:
        """Ask ``hub`` where clients work, and keep what counts in ``checkouts``."""
        self = super().__new__(cls)
        self._hub = hub
        self._checkouts = checkouts
        self._due = 0.0
        self._asking = TroubleLog(logger, "Connected repositories not listed")
        self._learning = TroubleLog(logger, "A connected repository was not added")
        return self

    def look_again(self) -> None:
        """Ask at the next look, whenever the last question was."""
        self._due = 0.0

    async def look(self) -> None:
        """Ask if it is time; a failure is logged and never stops the caller."""
        if time.monotonic() < self._due:
            return
        try:
            folders = await self._hub.repositories()
        except ProgrammerError:
            raise
        except Exception as error:  # the menu must survive any bad answer
            self._asking.failed(error)
            logger.debug("Repositories not listed", exc_info=True)
            return
        self._asking.worked()
        self._due = time.monotonic() + _ASK_SECONDS
        await asyncio.to_thread(self._learn, folders)

    def _learn(self, folders: frozenset[str]) -> None:
        failures: list[Exception] = []
        for folder in folders:
            try:
                self._checkouts.learn(folder)
            # RuntimeError: a loop of links. One bad folder stops no other.
            except (OSError, ValueError, RuntimeError) as error:
                logger.debug("Not added", exc_info=True)
                failures.append(error)
        if failures:
            self._learning.failed(failures[0])
        else:
            self._learning.worked()
