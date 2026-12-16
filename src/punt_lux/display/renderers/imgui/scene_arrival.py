"""SceneArrival -- what the Display learns from a scene once, as it arrives."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.renderers.imgui.log_room import LogRoom
from punt_lux.display.renderers.imgui.plot_audit import PlotAudit

if TYPE_CHECKING:
    from punt_lux.wire.model import SceneMessage

__all__ = ["SceneArrival"]


@final
class SceneArrival:
    """Read an arriving scene once so that painting it never has to.

    Plot defects are logged here, once per arrival, because nothing on the
    per-frame path may log. Each log's place in its flow is recorded here because
    a renderer cannot see its siblings.
    """

    __slots__ = ("_log_room", "_plots")

    _plots: PlotAudit
    _log_room: LogRoom

    def __new__(cls, plots: PlotAudit) -> Self:
        self = super().__new__(cls)
        self._plots = plots
        self._log_room = LogRoom()
        return self

    @property
    def plots(self) -> PlotAudit:
        """Return what audits plots and owns their bar plotter."""
        return self._plots

    @property
    def log_room(self) -> LogRoom:
        """Return which logs may take the room left below them."""
        return self._log_room

    def scene(self, msg: SceneMessage) -> None:
        """Audit the plots in ``msg`` and record where each log sits."""
        self._plots.scene(msg)
        self._log_room.assign(msg.elements)
