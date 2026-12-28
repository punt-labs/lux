"""What the list of enabled checkouts can say about each folder on it."""

from __future__ import annotations

from dataclasses import dataclass

from punt_lux.kernel.checkout import Checkout

__all__ = ["CheckoutRoll", "UnreadableCheckout"]


@dataclass(frozen=True, slots=True)
class UnreadableCheckout:
    """A listed folder whose markers cannot be read, so nothing is known of it."""

    checkout: Checkout
    error: OSError


@dataclass(frozen=True, slots=True)
class CheckoutRoll:
    """The listed checkouts that are enabled, and those that cannot be told.

    A folder that is gone or no longer enabled is in neither.
    """

    enabled: tuple[Checkout, ...] = ()
    unreadable: tuple[UnreadableCheckout, ...] = ()

    @property
    def known(self) -> tuple[Checkout, ...]:
        """Return every checkout that may still be enabled."""
        return self.enabled + tuple(found.checkout for found in self.unreadable)
