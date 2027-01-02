"""KeptLayout -- the layout, kept in its file between runs of the Display."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.settings.rooms_content import RoomsContent
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.display.settings.save_on_stop import SaveOnStop
from punt_lux.display.settings.saved_rooms import SavedRooms

if TYPE_CHECKING:
    from punt_lux.display.content_fits import ContentFits
    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.float_geometry import FloatGeometry
    from punt_lux.display.float_stack import FloatStack
    from punt_lux.display.tiling.tile_layout import TileLayout

__all__ = ["KeptLayout"]


@final
class KeptLayout:
    """Restore the arrangement, floating rects and levels and hand sizes; save them.

    Nothing is read or written until :meth:`start`.
    """

    _layout: TileLayout
    _floats: FloatGeometry
    _fits: ContentFits
    _stack: FloatStack
    _saved: SavedRooms
    __slots__ = ("_fits", "_floats", "_layout", "_saved", "_stack")

    def __new__(
        cls,
        layout: TileLayout,
        floats: FloatGeometry,
        fits: ContentFits,
        stack: FloatStack,
    ) -> Self:
        self = super().__new__(cls)
        self._layout = layout
        self._floats = floats
        self._fits = fits
        self._stack = stack
        self._saved = SavedRooms()
        return self

    def start(
        self,
        record_error: ErrorRecorder,
        file: RoomsFile | None = None,  # PY-TS-14 OK: None is the user's own file
    ) -> None:
        """Restore what ``file`` holds, and keep it up to date.

        The user's own file is also saved when the Display is told to stop.
        """
        if file is None:
            self._saved = SavedRooms(guard=SaveOnStop())
            file = RoomsFile.at_home()
        content = self._saved.open(file, record_error)
        self._layout.restore(content.layout)
        covered = content.covered
        self._floats.restore(content.windows, opening_anew=covered)
        self._stack.restore(content.stacking)
        self._fits.restore(
            hand_sized=content.hand_sized - covered,
            floated=content.windows.keys() - covered,
            outdated=content.outdated - covered,
        )

    def hold(self, *, is_dragging: bool) -> None:
        """Note the arrangement as it is now; a drag is one change, noted after."""
        if self._saved.is_open and not is_dragging:
            self._saved.hold(self._content())

    def save_arrival(self) -> None:
        """Persist a new inherited assignment without bypassing failed-save backoff."""
        if self._saved.layout_id:
            self.save()

    def save(self) -> None:
        """Save the arrangement as it stands, as the Display stops."""
        if self._saved.is_open:
            self._saved.hold(self._content())
            self._saved.save_owed()

    def _content(self) -> RoomsContent:
        return RoomsContent(
            self._layout.snapshot(),
            self._floats.rects,
            self._fits.hand_sized,
            self._fits.outdated,
            self._stack.order,
        )
