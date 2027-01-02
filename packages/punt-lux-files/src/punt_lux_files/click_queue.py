"""Run one job at a time, in the order asked for."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Self, final

from punt_lux.client.window_launch import WindowLaunch
from punt_lux.kernel.logging_config import failure_details
from punt_lux.kernel.programmer_error import ProgrammerError

from .open_refused import OpenRefusedError

__all__ = ["ClickQueue"]

logger = logging.getLogger(__name__)

type Job = Callable[[], Awaitable[None]]


@final
class ClickQueue:
    """Order the work so a slow read never overtakes, or holds up, the connection.

    ``put`` returns at once: the listener goes on answering the Hub while the
    job waits for its turn.
    """

    _jobs: asyncio.Queue[tuple[Job, asyncio.Future[None], WindowLaunch]]
    __slots__ = ("_jobs",)

    def __new__(cls) -> Self:
        """Start with nothing to do."""
        self = super().__new__(cls)
        self._jobs = asyncio.Queue()
        return self

    def put(self, job: Job) -> asyncio.Future[None]:
        """Queue ``job``; the future resolves once it has run."""
        done: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._jobs.put_nowait((job, done, WindowLaunch.current()))
        return done

    async def serve(self) -> None:
        """Run queued jobs until cancelled; a failed job never stops the next.

        Raises:
            ProgrammerError: a job ran into a bug.
        """
        while True:
            job, done, launch = await self._jobs.get()
            try:
                with launch.serving():
                    await job()
            except ProgrammerError:
                raise
            except OpenRefusedError as refusal:  # the asker's answer, no fault
                if not done.done():
                    done.set_exception(refusal)
                    done.exception()
            except Exception as error:  # the daemon outlives any one click
                # The message may name a file in a repository.
                logger.warning("A click was not handled: %s", failure_details(error))
                logger.debug("A click was not handled", exc_info=True)
                if not done.done():
                    done.set_exception(error)
                    done.exception()  # read here: most callers never await it
            else:
                if not done.done():
                    done.set_result(None)
