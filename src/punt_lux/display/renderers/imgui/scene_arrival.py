"""SceneArrival -- what the Display learns from a scene once, as it arrives."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final
from weakref import WeakKeyDictionary, WeakSet

from punt_lux.display.images.trailing_room import TrailingRoom
from punt_lux.display.renderers.imgui.flow_room import Flow
from punt_lux.display.renderers.imgui.log_room import LogRoom
from punt_lux.display.renderers.imgui.plot_audit import PlotAudit
from punt_lux.wire.model.elements.image import ImageElement

if TYPE_CHECKING:
    from punt_lux.display.images.picture_viewer import PictureRoom
    from punt_lux.wire.model import SceneMessage

__all__ = ["SceneArrival"]


@final
class SceneArrival:
    """Read an arriving scene once so that painting it never has to.

    Plot defects are logged here, once per arrival, because nothing on the
    per-frame path may log. Each log's place in its flow is recorded here because
    a renderer cannot see its siblings; so is the room each picture may take.
    """

    __slots__ = ("_filling", "_log_room", "_plots", "_sharing", "_trailing")

    _plots: PlotAudit
    _log_room: LogRoom
    _filling: WeakSet[ImageElement]
    _sharing: WeakSet[ImageElement]
    _trailing: WeakKeyDictionary[ImageElement, TrailingRoom]

    def __new__(cls, plots: PlotAudit) -> Self:
        self = super().__new__(cls)
        self._plots = plots
        self._log_room = LogRoom()
        self._filling = WeakSet()
        self._sharing = WeakSet()
        self._trailing = WeakKeyDictionary()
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

    def trailing(self, picture: ImageElement) -> TrailingRoom:
        """Return what a picture filling its column must leave below it."""
        return self._trailing.get(picture, TrailingRoom((), 0))

    def scene(self, msg: SceneMessage) -> None:
        """Audit the plots in ``msg`` and record where logs and pictures sit."""
        self._plots.scene(msg)
        self._log_room.assign(msg.elements)
        for placed in Flow.of_scene().walk(msg.elements):
            picture = placed.element
            # Pictures stacked with one another each keep their own size.
            if not isinstance(picture, ImageElement) or placed.stacks_with(
                ImageElement
            ):
                continue
            # A window's content height counts the tallest column, so in one the
            # picture fills and leaves room only for what is stacked after it.
            if placed.stands_alone or placed.is_in_columns:
                self._filling.add(picture)
                self._trailing[picture] = TrailingRoom(
                    placed.ids_after(), placed.unnamed_rules_after()
                )
            else:
                self._sharing.add(picture)
