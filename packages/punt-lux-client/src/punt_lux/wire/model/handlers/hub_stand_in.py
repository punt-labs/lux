"""HubHandlerStandIn — one Hub-side handler, as the Display knows of it.

A scene crosses the Hub→Display wire as JSON, so the Hub's handlers never
cross: they are code, and the Display must not run code a peer sent (DES-111).
What crosses instead is how many handlers each interactive bucket holds on the
Hub. The Display puts one stand-in per handler into the bucket, and
``wrap_handlers_for_remote`` then groups the bucket into one
``RemoteDispatchGroup`` exactly as it grouped the real handlers before, so an
interaction is sent to the Hub and the Hub runs the real chain.

A stand-in is never called: the group sends instead of calling what it wraps.
A call means a Display-side element fired without being wrapped, which is a
defect, so it raises :class:`ProgrammerError` rather than doing nothing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.kernel.programmer_error import ProgrammerError

if TYPE_CHECKING:
    from punt_lux.wire.model.event_kinds import EventKind
    from punt_lux.wire.model.event_protocol import Event

__all__ = ["HubHandlerStandIn"]


@final
class HubHandlerStandIn:
    """Stands for one handler that runs on the Hub, never on the Display."""

    __slots__ = ("_element_id", "_event_kind")

    _element_id: str
    _event_kind: EventKind

    def __new__(cls, *, element_id: str, event_kind: EventKind) -> Self:
        self = super().__new__(cls)
        self._element_id = element_id
        self._event_kind = event_kind
        return self

    @property
    def event_kind(self) -> EventKind:
        """Return the wire event kind of the Hub bucket this handler belongs to."""
        return self._event_kind

    def __call__(self, event: Event) -> None:
        """Refuse to run: the Hub holds the handler this stands for."""
        msg = (
            f"{self._event_kind} handler for element {self._element_id!r} runs on "
            f"the Hub; the Display fired {type(event).__name__} without the "
            "remote-dispatch wrap"
        )
        raise ProgrammerError(msg)

    def __repr__(self) -> str:
        return f"HubHandlerStandIn({self._element_id!r}, {self._event_kind!r})"
