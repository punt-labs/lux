"""HeldInteraction -- one buffered interaction and where it stands in delivery."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.display.connection.delivery_report import Delivery
    from punt_lux.display.fate import Fate
    from punt_lux.wire.model import RemoteEventHandlerInvocation

__all__ = ["HeldInteraction"]

_FATES: dict[Delivery, Fate] = {
    "sent": "left",
    "dropped": "dropped",
    "deferred": "held",
    "refused": "held",
}


@final
class HeldInteraction:
    """An interaction, the time it was first held, and its delivery state.

    It is *queued* (offerable from ``not_before`` on) or *in flight* (handed to the
    connection thread, whose report has not come back). An in-flight interaction is
    already out of the render thread's hands, so nothing here may discard it.
    """

    _key: int
    _event: RemoteEventHandlerInvocation
    _held_at: float
    _not_before: float
    _is_in_flight: bool
    __slots__ = ("_event", "_held_at", "_is_in_flight", "_key", "_not_before")

    def __new__(
        cls, key: int, event: RemoteEventHandlerInvocation, held_at: float
    ) -> Self:
        self = super().__new__(cls)
        self._key = key
        self._event = event
        self._held_at = held_at
        self._not_before = held_at
        self._is_in_flight = False
        return self

    @property
    def key(self) -> int:
        """The name the connection thread reports this interaction's fate under."""
        return self._key

    @property
    def event(self) -> RemoteEventHandlerInvocation:
        """The interaction itself."""
        return self._event

    @property
    def held_at(self) -> float:
        """The monotonic time it was first held."""
        return self._held_at

    @property
    def is_in_flight(self) -> bool:
        """Whether it was handed to the connection thread and not yet reported."""
        return self._is_in_flight

    def is_offerable(self, now: float) -> bool:
        """Whether it is queued and its backoff, if any, has passed."""
        return not self._is_in_flight and now >= self._not_before

    def put_in_flight(self) -> None:
        """Record that the connection thread now has it."""
        self._is_in_flight = True

    def apply(self, delivery: Delivery, retry_at: float) -> Fate:
        """Take the connection thread's report; return what became of it.

        ``sent`` and ``dropped`` end its stay (``dropped`` means the Hub never gets
        it). ``deferred`` and ``refused`` queue it again, not before ``retry_at``.
        """
        self._is_in_flight = False
        fate = _FATES[delivery]
        if fate == "held":
            self._not_before = retry_at
        return fate
