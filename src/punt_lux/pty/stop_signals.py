"""Hold a daemon's stop signals pending while it starts, then relay them to it."""

from __future__ import annotations

import signal
from contextlib import contextmanager
from typing import TYPE_CHECKING, ClassVar, Protocol, Self, final

from punt_lux.kernel.logging_config import record_signal

if TYPE_CHECKING:
    from collections.abc import Generator
    from types import FrameType


class Stoppable(Protocol):
    """What a stop signal is relayed to."""

    def stop(self) -> None: ...


@final
class StopSignals:
    """SIGTERM and SIGINT, held pending until the daemon's handlers are in place."""

    NUMBERS: ClassVar[frozenset[signal.Signals]] = frozenset(
        {signal.SIGTERM, signal.SIGINT}
    )

    @classmethod
    @contextmanager
    def held(cls) -> Generator[None]:
        """Block the stop signals; one that arrives stays pending until the block ends.

        Leaving the block, by return or by exception, restores the previous mask,
        and a pending signal is then delivered to the handler installed by then.
        """
        previous = signal.pthread_sigmask(signal.SIG_BLOCK, cls.NUMBERS)
        try:
            yield
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, previous)


@final
class StopRelay:
    """The stop handler: records the signal and stops the daemon once there is one.

    It is installed before the daemon is built. A stop that is delivered while no
    daemon exists (the start failed) is recorded and changes nothing else, so the
    process still ends with the start failure's status.
    """

    _target: Stoppable | None

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._target = None
        return self

    def install(self) -> None:
        """Make this the handler of every stop signal."""
        for number in StopSignals.NUMBERS:
            signal.signal(number, self._handle)

    def attach(self, target: Stoppable) -> None:
        """Relay later stops to ``target``."""
        self._target = target

    def _handle(self, number: int, _frame: FrameType | None) -> None:
        record_signal(number)
        if self._target is not None:
            self._target.stop()
