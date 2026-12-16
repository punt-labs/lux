"""AnonymousPlot — one id-less plot as one arrival of its scene sent it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.replica.widget_state import WidgetState

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.plot import PlotElement

__all__ = ["AnonymousPlot"]


@final
class AnonymousPlot:
    """One id-less plot as one arrival of its scene sent it.

    ``key`` is the push id ImPlot keys the plot's view by, and ``state`` holds
    what the renderer remembers about it. Both last exactly as long as that
    view: a new arrival builds new ones.
    """

    _plot: PlotElement
    _key: str
    _state: WidgetState
    __slots__ = ("_key", "_plot", "_state")

    def __new__(cls, plot: PlotElement, key: str) -> Self:
        self = super().__new__(cls)
        self._plot = plot
        self._key = key
        self._state = WidgetState()
        return self

    @property
    def plot(self) -> PlotElement:
        """Return the plot this entry belongs to."""
        return self._plot

    @property
    def key(self) -> str:
        """Return the push id of this plot for this arrival."""
        return self._key

    @property
    def state(self) -> WidgetState:
        """Return the memory of this plot for this arrival."""
        return self._state
