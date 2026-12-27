"""Hold a daemon's stop signals pending while it starts, then relay them to it."""

from __future__ import annotations

import signal
from contextlib import contextmanager
from typing import TYPE_CHECKING, ClassVar, Protocol, Self, final

from punt_lux.kernel.logging_config import record_signal

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from types import FrameType


class Stoppable(Protocol):
    """What a daemon's signals are relayed to."""

    def stop(self) -> None: ...


@final
class StopSignals:
    """SIGTERM and SIGINT, held pending until the daemon's handlers are in place."""

    NUMBERS: ClassVar[frozenset[signal.Signals]] = frozenset(
        {signal.SIGTERM, signal.SIGINT}
    )

    # Asks for a hand-over to new code; held with the stop signals.
    HANDOVER: ClassVar[signal.Signals] = signal.SIGUSR2

    @classmethod
    def all(cls) -> frozenset[signal.Signals]:
        """Every signal the daemon handles."""
        return cls.NUMBERS | {cls.HANDOVER}

    @classmethod
    def release(cls) -> None:
        """Deliver what has been held since before ``exec``, which keeps the mask."""
        signal.pthread_sigmask(signal.SIG_UNBLOCK, cls.all())

    @classmethod
    @contextmanager
    def held(cls) -> Generator[None]:
        """Block the stop signals; one that arrives stays pending until the block ends.

        Leaving the block, by return or by exception, restores the previous mask,
        and a pending signal is then delivered to the handler installed by then.
        """
        previous = signal.pthread_sigmask(signal.SIG_BLOCK, cls.all())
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

    _actions: dict[int, Callable[[], None]]  # empty until a daemon is attached

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._actions = {}
        return self

    def install(self) -> None:
        """Make this the handler of every stop signal."""
        for number in StopSignals.all():
            signal.signal(number, self._handle)

    def attach(self, target: Stoppable, hand_over: Callable[[], None]) -> None:
        """Relay later stops to ``target``, hand-over requests to ``hand_over``."""
        self._actions = dict.fromkeys(StopSignals.NUMBERS, target.stop)
        self._actions[StopSignals.HANDOVER] = hand_over

    def _handle(self, number: int, _frame: FrameType | None) -> None:
        record_signal(number)
        if action := self._actions.get(number):
            action()
