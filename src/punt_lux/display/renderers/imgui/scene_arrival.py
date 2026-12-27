"""SceneArrival -- what the Display learns from a scene once, as it arrives."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final
from weakref import WeakSet

from punt_lux.display.renderers.imgui.log_room import LogRoom
from punt_lux.display.renderers.imgui.plot_audit import PlotAudit
from punt_lux.display.replica.element_walk import SceneTreeWalk
from punt_lux.wire.model.elements.image import ImageElement

if TYPE_CHECKING:
    from punt_lux.display.images.picture_viewer import PictureRoom
    from punt_lux.wire.model import Element, SceneMessage

__all__ = ["SceneArrival"]


@final
class SceneArrival:
    """Read an arriving scene once so that painting it never has to.

    Plot defects are logged here, once per arrival, because nothing on the
    per-frame path may log. Each log's place in its flow is recorded here because
    a renderer cannot see its siblings; so is the room a scene's one picture takes.
    """

    __slots__ = ("_filling", "_log_room", "_plots", "_sharing")

    _plots: PlotAudit
    _log_room: LogRoom
    _filling: WeakSet[ImageElement]
    _sharing: WeakSet[ImageElement]

    def __new__(cls, plots: PlotAudit) -> Self:
        self = super().__new__(cls)
        self._plots = plots
        self._log_room = LogRoom()
        self._filling = WeakSet()
        self._sharing = WeakSet()
        return self

    @property
    def plots(self) -> PlotAudit:
        """Return what audits plots and owns their bar plotter."""
        return self._plots

    @property
    def log_room(self) -> LogRoom:
        """Return which logs may take the room left below them."""
        return self._log_room

    def room_for(self, picture: ImageElement) -> PictureRoom:
        """Return what ``picture`` may take of its window."""
        if picture in self._filling:
            return "window"
        return "left" if picture in self._sharing else "own"

    def scene(self, msg: SceneMessage) -> None:
        """Audit the plots in ``msg`` and record where logs and pictures sit."""
        self._plots.scene(msg)
        self._log_room.assign(msg.elements)
        match msg.elements:
            case [ImageElement() as picture]:
                self._filling.add(picture)
            case elements:
                self._share(elements)

    def _share(self, elements: list[Element]) -> None:
        """Give the only picture of a scene what its neighbours leave."""
        pictures = [e for e in elements if isinstance(e, ImageElement)]
        others = [e for e in elements if not isinstance(e, ImageElement)]
        if len(pictures) == 1 and not SceneTreeWalk().contains(others, ImageElement):
            self._sharing.add(pictures[0])
