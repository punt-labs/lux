"""PictureView -- how far one picture is zoomed, and which part of it shows."""

from __future__ import annotations

from typing import ClassVar, Self, final

from punt_lux.display.images.extent import Extent
from punt_lux.display.images.room_share import RoomShare

__all__ = ["PictureView"]


@final
class PictureView:
    """Own the zoom and position of one picture; Display-local (DES-046).

    A view starts *fitted*: the whole picture, never enlarged, refitted whenever
    its room changes. Zooming or panning makes it the user's own, until they ask
    for the fit again or a different picture takes its place.
    """

    _MAX_ZOOM: ClassVar[float] = 32.0
    # How far below the fit the user may zoom out.
    _MIN_OF_FIT: ClassVar[float] = 0.25

    _source: str
    _picture: Extent
    _room: Extent
    _zoom: float
    _centre: tuple[float, float]  # the picture pixel at the middle of the room
    _is_fitted: bool
    _share: RoomShare
    __slots__ = (
        "_centre",
        "_is_fitted",
        "_picture",
        "_room",
        "_share",
        "_source",
        "_zoom",
    )

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._source = ""
        self._picture = self._room = Extent.unknown()
        self._zoom = 1.0
        self._centre = (0.0, 0.0)
        self._is_fitted = True
        self._share = RoomShare()
        return self

    @property
    def zoom(self) -> float:
        """Return the screen pixels drawn per picture pixel."""
        return self._zoom

    @property
    def is_fitted(self) -> bool:
        """Return whether the view follows the fit."""
        return self._is_fitted

    @property
    def share(self) -> RoomShare:
        """Return what gives this picture the room its neighbours leave."""
        return self._share

    @property
    def room(self) -> Extent:
        """Return the room last shown in, unknown before the first showing."""
        return self._room

    def show(self, source: str, picture: Extent, room: Extent) -> None:
        """Take what is being shown now and where; call once before painting.

        Args:
            source: The picture's path or inline data; a new one starts fitted.
            picture: The picture's size in pixels.
            room: The size of the space it is shown in.
        """
        if source is not self._source:  # a re-send brings an equal, new string
            if source != self._source:
                self._is_fitted = True
            self._source = source
        self._picture, self._room = picture, room
        if self._is_fitted:
            self._zoom = picture.fit_scale(room)
            self._centre = (picture.width / 2, picture.height / 2)

    def origin(self) -> tuple[float, float]:
        """Return the picture's top left corner, from the room's, in whole pixels.

        A picture smaller than the room is centred; a larger one never leaves a
        gap at an edge.
        """
        shown = self._picture.scaled(self._zoom)
        x = self._along(shown.width, self._room.width, self._centre[0])
        y = self._along(shown.height, self._room.height, self._centre[1])
        return (float(round(x)), float(round(y)))

    def shown(self) -> Extent:
        """Return the size the picture is drawn at."""
        return self._picture.scaled(self._zoom)

    def zoom_by(self, factor: float, at: tuple[float, float]) -> None:
        """Zoom by ``factor``, keeping the picture point under ``at`` still."""
        left, top = self.origin()
        x, y = (at[0] - left) / self._zoom, (at[1] - top) / self._zoom
        self._set_zoom(self._zoom * factor)
        self._centre_on(at[0] - x * self._zoom, at[1] - y * self._zoom)

    def zoom_about_middle(self, factor: float) -> None:
        """Zoom by ``factor`` about the middle of the room, as a button does."""
        self.zoom_by(factor, (self._room.width / 2, self._room.height / 2))

    def pan(self, dx: float, dy: float) -> None:
        """Move the picture with the pointer."""
        if dx or dy:
            left, top = self.origin()
            self._is_fitted = False
            self._centre_on(left + dx, top + dy)

    def actual_size(self) -> None:
        """Show one picture pixel on one screen pixel."""
        self.zoom_about_middle(1.0 / self._zoom)

    def fit(self) -> None:
        """Show the whole picture again, and follow the room from now on."""
        self._is_fitted = True
        self.show(self._source, self._picture, self._room)

    def _set_zoom(self, zoom: float) -> None:
        lowest = self._picture.fit_scale(self._room) * self._MIN_OF_FIT
        self._zoom = min(max(zoom, lowest), self._MAX_ZOOM)
        self._is_fitted = False

    def _centre_on(self, left: float, top: float) -> None:
        """Place the picture's corner at ``(left, top)``, then keep it inside."""
        self._centre = (
            (self._room.width / 2 - left) / self._zoom,
            (self._room.height / 2 - top) / self._zoom,
        )
        # Keep the centre where the picture really is, so a drag past an edge
        # does not have to be undone before the picture moves back.
        left, top = self.origin()
        shown = self.shown()
        self._centre = (
            (self._room.width / 2 - left) / self._zoom
            if shown.width > self._room.width
            else self._picture.width / 2,
            (self._room.height / 2 - top) / self._zoom
            if shown.height > self._room.height
            else self._picture.height / 2,
        )

    def _along(self, shown: float, room: float, centre: float) -> float:
        if shown <= room:
            return (room - shown) / 2
        return min(max(room / 2 - centre * self._zoom, room - shown), 0.0)
