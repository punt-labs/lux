"""``AdmittedMessage`` -- a message with the place it took in publication order."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from punt_lux.wire.model.messages.observer import ObserverMessage

__all__ = ["AdmittedMessage"]


@final
@dataclass(frozen=True, slots=True)
class AdmittedMessage:
    """One message an inbox admitted, numbered in the order it was published.

    The number is what lets a message handed to a wait and then given back return
    to its place in the queue, whatever order the waits are cancelled in.
    """

    sequence: int
    message: ObserverMessage
