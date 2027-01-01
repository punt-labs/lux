"""A path clicked in a terminal, and the Hub's built-in handler for it.

The handler runs under the store's write lock, so it only hands the click on.
What opens a path calls operations, which the domain may not, so the
composition root binds it here.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Protocol, Self, final

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.terminal import TerminalElement
    from punt_lux.wire.model.ids import ElementId, SceneId
    from punt_lux.wire.model.path_interaction import PathClicked
    from punt_lux.wire.model.scope import Scope

__all__ = [
    "OpenTerminalPath",
    "PathClick",
    "PathOpener",
    "PlacedPathOpener",
    "hub_path_opener",
]

logger = logging.getLogger(__name__)


class TerminalRooms(Protocol):
    """The placement authority on a Hub that tracks Rooms."""

    def terminal_click(
        self, scene: SceneId, element: ElementId, session: str
    ) -> Scope | None:
        """Bind the terminal as it stands before the queue accepts the click."""
        ...

    def room_for(self, scope: Scope) -> str | None:
        """Revalidate the original showing and its uninterrupted visit."""
        ...


@dataclass(frozen=True, slots=True)
class _BoundClick:
    rooms: TerminalRooms
    scope: Scope

    def current(self) -> bool:
        return bool(self.rooms.room_for(self.scope))


@dataclass(frozen=True, slots=True)
class PathClick:
    """One click: which terminal element, its session, and the path as written."""

    scene_id: SceneId
    element_id: ElementId
    session: str
    path: str = field(repr=False)  # screen text, kept out of every log line
    bound: _BoundClick | None = field(default=None, repr=False)

    @property
    def current(self) -> bool:
        """Discard a click that outlived the window or its placement."""
        return self.bound is None or self.bound.current()


class PathOpener(Protocol):
    """Open what a click names, without blocking the caller."""

    def open(self, click: PathClick) -> None:
        """Take the click and return at once."""
        ...


@final
@dataclass(frozen=True, slots=True)
class PlacedPathOpener:
    """Capture a trusted terminal context synchronously under the dispatch lock."""

    rooms: TerminalRooms
    queue: PathOpener

    def open(self, click: PathClick) -> None:
        """Queue only a terminal the placement authority can still identify."""
        scope = self.rooms.terminal_click(
            click.scene_id, click.element_id, click.session
        )
        if scope is not None:
            self.queue.open(replace(click, bound=_BoundClick(self.rooms, scope)))


@final
class _NoPathOpener:
    __slots__ = ()

    def open(self, click: PathClick) -> None:
        logger.warning("path click on %s dropped: no opener", click.element_id)


@final
class PathOpenerBinding:
    """The opener the built-in handler hands clicks to, set at composition."""

    _opener: PathOpener
    __slots__ = ("_opener",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._opener = _NoPathOpener()
        return self

    def bind(self, opener: PathOpener) -> None:
        """Install the opener every later click goes to."""
        self._opener = opener

    def open(self, click: PathClick) -> None:
        """Hand the click to the bound opener."""
        self._opener.open(click)


hub_path_opener = PathOpenerBinding()


# A dataclass, because a write deep-copies the element with its handlers and a
# constructor with a required argument cannot be copied.
@final
@dataclass(frozen=True, slots=True)
class OpenTerminalPath:
    """A terminal element's handler for a clicked path."""

    # The element rather than its session alone, so a checkpoint's copy of the
    # element carries a handler that reads the copy.
    _element: TerminalElement

    def __call__(self, event: PathClicked) -> None:
        """Hand the clicked path on to be opened."""
        hub_path_opener.open(
            PathClick(
                event.scene_id, event.element_id, self._element.session, event.path
            )
        )
