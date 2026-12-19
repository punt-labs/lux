"""DeliveryReport -- what became of the interactions the render thread offered."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, final

__all__ = ["Delivery", "DeliveryReport", "InteractionOutcome"]

# What the connection thread did with one offered interaction.
#   sent     the bytes have fully left the client's buffer
#   dropped  the event names no Hub: it can never be delivered
#   deferred no live client declares its Hub (absent or mid-reconnect), or the
#            client ended before the bytes left: hold it and offer it again
#   refused  the client's buffer is over its cap: hold it and offer it again
type Delivery = Literal["sent", "dropped", "deferred", "refused"]


@final
@dataclass(frozen=True, slots=True)
class InteractionOutcome:
    """One offered interaction, by its key, and what became of it."""

    key: int
    delivery: Delivery


@final
@dataclass(frozen=True, slots=True)
class DeliveryReport:
    """The outcomes of offered interactions, in the order they were settled."""

    outcomes: tuple[InteractionOutcome, ...]
