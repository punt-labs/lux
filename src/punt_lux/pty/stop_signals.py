"""Hold the stop signals pending while a daemon binds, so none is lost to a default."""

from __future__ import annotations

import signal
from contextlib import contextmanager
from typing import TYPE_CHECKING, ClassVar

if TYPE_CHECKING:
    from collections.abc import Generator


class StopSignals:
    """SIGTERM and SIGINT, held pending until the daemon's handlers are in place."""

    NUMBERS: ClassVar[frozenset[signal.Signals]] = frozenset(
        {signal.SIGTERM, signal.SIGINT}
    )

    @classmethod
    @contextmanager
    def held(cls) -> Generator[None]:
        """Block the stop signals; leaving the block delivers any that arrived.

        A signal that arrives while blocked stays pending and runs the handler
        installed before the block ends. There is no moment at which a stop signal
        meets the default disposition after the socket exists.
        """
        previous = signal.pthread_sigmask(signal.SIG_BLOCK, cls.NUMBERS)
        try:
            yield
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, previous)
