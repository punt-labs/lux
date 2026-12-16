"""AnonymousPlots — the key and the memory of each plot that carries no id."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.renderers.imgui.anonymous_plot import AnonymousPlot
from punt_lux.display.renderers.imgui.plot_audit import PlotSite

if TYPE_CHECKING:
    from punt_lux.wire.model import SceneMessage
    from punt_lux.wire.model.elements.plot import PlotElement

__all__ = ["AnonymousPlots"]


@final
class AnonymousPlots:
    """Give each id-less plot of an arriving scene a key no earlier plot had.

    ImPlot keeps a plot's view under its push id, so an address reused by a later
    push must not look like the earlier plot. A counter across every arrival
    makes each key new. The memory kept under it is dropped when the scene
    arrives again, and none of it reaches the scene's own widget state.
    """

    _generation: int
    _by_scene: dict[str, tuple[AnonymousPlot, ...]]
    _by_object: dict[int, AnonymousPlot]
    __slots__ = ("_by_object", "_by_scene", "_generation")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._generation = 0
        self._by_scene = {}
        self._by_object = {}
        return self

    def arrive(self, msg: SceneMessage) -> None:
        """Enrol the id-less plots of ``msg`` and forget the scene's earlier ones."""
        self._generation += 1
        for old in self._by_scene.get(msg.id, ()):
            self._by_object.pop(id(old.plot), None)
        entries = tuple(
            entry
            for site in PlotSite.in_scene(msg)
            if (entry := site.anonymous_entry(self._generation)) is not None
        )
        self._by_scene[msg.id] = entries
        self._by_object.update({id(entry.plot): entry for entry in entries})

    def of(self, plot: PlotElement) -> AnonymousPlot:
        """Return the entry of ``plot``; one painted before it arrived has no memory."""
        entry = self._by_object.get(id(plot))
        if entry is not None and entry.plot is plot:
            return entry
        return AnonymousPlot(plot, f"anon-unarrived-{id(plot)}")
