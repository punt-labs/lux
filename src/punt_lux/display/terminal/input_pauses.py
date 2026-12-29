"""Every terminal's pause on input, and what turns one on.

Keys typed while no Display ran reached nothing, and a new process cannot tell
whether there were any. So a terminal that was already running when this process
started is paused: it may hold part of a line whose rest was lost. Only the
daemon that owns a terminal knows its age, so no record on this machine is
needed, and one that cannot tell the age is taken to be old.

A Hub that restarts is still the same Hub, by the persistent instance ID it
declares (DES-166), so its terminals keep the pauses they had: a resumed one
stays resumed and a paused one stays paused.

Keys lost later pause every terminal, since focus may have moved to another
shell. Each terminal is resumed on its own, so that none runs a line its user
has not looked at.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.terminal.input_hold import InputHold
from punt_lux.display.terminal.lost_keys import LostKeys
from punt_lux.kernel.peer_text import PeerText
from punt_lux.kernel.usage import TERMINAL_USAGE
from punt_lux.terminal.boot_clock import BootClock
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.kernel.usage import InputPauseCause

__all__ = ["HubInputPauses", "InputPauses"]

logger = logging.getLogger(__name__)

# A Hub's host, its instance ID (its process ID if it declared none), a session.
type _Terminal = tuple[str, str | int, str]


@final
class InputPauses:
    """One pause for each terminal; the render thread alone uses it.

    A terminal is its owning Hub's: the same session id under another Hub
    instance is judged and resumed on its own. An undeclared instance ID matches
    no other process.
    """

    RESTARTED = "Paused: Lux just got here and may have missed keys."
    DISCARDED = "Paused: gremlins may have eaten some keys."
    RESUME = "Check the line, focus here, press Ctrl+Shift+Space."

    _clock: Callable[[], float]
    _started: float
    _keys: LostKeys
    _instances: dict[HubId, str]  # the persistent ID each Hub process declared
    _holds: dict[_Terminal, InputHold]
    _judged: set[_Terminal]  # only the first attach counts
    _paused_at: dict[_Terminal, float]
    __slots__ = (
        "_clock",
        "_holds",
        "_instances",
        "_judged",
        "_keys",
        "_paused_at",
        "_started",
    )

    def __new__(cls, clock: Callable[[], float] = BootClock.seconds) -> Self:
        self = super().__new__(cls)
        self._clock, self._started = clock, clock()
        self._keys = LostKeys(self.lose_all)
        self._instances, self._holds, self._judged = {}, {}, set()
        self._paused_at = {}
        return self

    @property
    def keys(self) -> LostKeys:
        """Return the watch for keys that no terminal could take."""
        return self._keys

    @property
    def running_s(self) -> float:
        """Return how long this Display has run."""
        return self._clock() - self._started

    def for_hub(self, hub: HubId) -> HubInputPauses:
        """Return the pauses of the terminals ``hub`` owns."""
        return HubInputPauses(self, hub)

    def identified(self, hub: HubId, instance_id: str) -> None:
        """Note the instance ID ``hub`` declared; ``""`` declares none.

        Call before any of ``hub``'s terminals is looked up.
        """
        self._instances[hub] = instance_id

    def hold_for(self, terminal: HubScopedKey) -> InputHold:
        """Return ``terminal``'s pause."""
        key = self._key(terminal)
        if (hold := self._holds.get(key)) is None:
            hold = self._holds[key] = InputHold()
        return hold

    def lose_all(
        self,
        why: str = "keys were typed that no terminal could take",
        cause: InputPauseCause = "unseen_keys",
    ) -> None:
        """Pause every terminal there is now."""
        for key, hold in self._holds.items():
            if not hold.is_held:
                self._report_pause(key, why, cause)
            hold.lose()

    def describe(self, terminal: HubScopedKey) -> str:
        """Name ``terminal`` and the Hub that owns it, as log lines do."""
        return self._describe(self._key(terminal))

    def resumed(self, terminal: HubScopedKey) -> float:
        """Return how long the pause that just ended on ``terminal`` lasted."""
        now = self._clock()
        return now - self._paused_at.pop(self._key(terminal), now)

    def judge(
        self, terminal: HubScopedKey, age_s: float | None, asked_s: float
    ) -> None:
        """Pause ``terminal`` unless it started after this Display did.

        ``age_s`` is the daemon's answer to an attach asked when this Display
        had run ``asked_s``; None when the daemon cannot tell.
        """
        if (key := self._key(terminal)) in self._judged:
            return
        self._judged.add(key)
        if age_s is None or age_s >= asked_s:
            if not (hold := self.hold_for(terminal)).is_held:
                age = "of unknown age" if age_s is None else f"{age_s:.0f} s old"
                why = (
                    f"the terminal is {age} and this Display started later, "
                    "so keys may have been missed"
                )
                self._report_pause(key, why, "restarted")
            hold.restart()

    def _report_pause(self, key: _Terminal, why: str, cause: InputPauseCause) -> None:
        self._paused_at[key] = self._clock()
        TERMINAL_USAGE.paused(cause)
        logger.info("%s: input paused because %s", self._describe(key), why)

    @staticmethod
    def _describe(key: _Terminal) -> str:
        host, process, session = key
        hub = (
            f"pid {process}"
            if isinstance(process, int)
            else f"instance {PeerText(process).field(11)}"
        )
        return f"Terminal {session} of Hub {PeerText(host).logged()} ({hub})"

    def _key(self, terminal: HubScopedKey) -> _Terminal:
        hub = terminal.hub
        return hub.hostname, self._instances.get(hub) or hub.pid, terminal.local


@final
class HubInputPauses:
    """One Hub's terminals among a Display's pauses, told by their session ids."""

    _pauses: InputPauses
    _hub: HubId
    __slots__ = ("_hub", "_pauses")

    def __new__(cls, pauses: InputPauses, hub: HubId) -> Self:
        self = super().__new__(cls)
        self._pauses, self._hub = pauses, hub
        return self

    @classmethod
    def alone(cls) -> Self:
        """Return pauses no other terminal shares, for a replica outside a pool."""
        return cls(InputPauses(), HubId.stub())

    @property
    def keys(self) -> LostKeys:
        """Return the Display's watch for keys that no terminal could take."""
        return self._pauses.keys

    @property
    def running_s(self) -> float:
        """Return how long the Display has run."""
        return self._pauses.running_s

    def hold_for(self, session: str) -> InputHold:
        """Return ``session``'s pause."""
        return self._pauses.hold_for(HubScopedKey(self._hub, session))

    def lose_all(self, why: str, cause: InputPauseCause) -> None:
        """Pause every terminal of the Display, whichever Hub owns it."""
        self._pauses.lose_all(why, cause)

    def describe(self, session: str) -> str:
        """Name ``session`` and its Hub, as log lines do."""
        return self._pauses.describe(HubScopedKey(self._hub, session))

    def resumed(self, session: str) -> float:
        """Return how long ``session``'s pause, just ended, lasted."""
        return self._pauses.resumed(HubScopedKey(self._hub, session))

    def judge(self, session: str, age_s: float | None, asked_s: float) -> None:
        """Pause ``session`` if it is at least as old as the Display."""
        self._pauses.judge(HubScopedKey(self._hub, session), age_s, asked_s)
