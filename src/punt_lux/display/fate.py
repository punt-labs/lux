"""Fate -- what became of an interaction the connection thread reported on."""

from __future__ import annotations

from typing import Literal

__all__ = ["Fate"]

# left: sent; dropped: the Hub can never get it; held: queued to be offered again.
type Fate = Literal["left", "dropped", "held"]
