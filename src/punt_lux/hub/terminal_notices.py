"""The short message a clicked terminal shows when its path did not open."""

from __future__ import annotations

import logging
import threading
from contextlib import nullcontext
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.ownership_error import HubOwnershipError
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.update import SetProperty

if TYPE_CHECKING:
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.hub.path_clicks import PathClick
    from punt_lux.hub.replicator import HubReplicator

__all__ = ["TerminalNotices"]

logger = logging.getLogger(__name__)

_SHOWN_S = 5.0
_UNOWNED = ConnectionId("terminal-notices")  # writes where no connection owns


@final
class TerminalNotices:
    """Write a terminal element's message and take it down again."""

    _display: HubDisplay
    _replicator: HubReplicator
    _shown_s: float
    _lock: threading.Lock
    _timers: dict[tuple[str, str], threading.Timer]  # by scene and element
    __slots__ = ("_display", "_lock", "_replicator", "_shown_s", "_timers")

    def __new__(
        cls,
        display: HubDisplay,
        replicator: HubReplicator,
        *,
        shown_s: float = _SHOWN_S,
    ) -> Self:
        self = super().__new__(cls)
        self._display, self._replicator = display, replicator
        self._shown_s = shown_s
        self._lock = threading.Lock()
        self._timers = {}
        return self

    def owner(self, click: PathClick) -> ConnectionId:
        """Return who owns the clicked element.

        Raises:
            LookupError: The element is gone, or nobody owns it now.
        """
        owner = self._display.owner_of(click.scene_id, click.element_id)
        if owner is None:
            msg = f"no owner for element {click.element_id}"
            raise LookupError(msg)
        return owner

    def say(self, click: PathClick, words: str) -> None:
        """Show ``words`` on the clicked terminal for a few seconds."""
        if not click.current:
            return
        key = click.scene_id, click.element_id
        with self._lock:
            self._cancel(key)
            if not self._write(click, words):
                return
            timer = threading.Timer(self._shown_s, self._expire, (click,))
            timer.daemon = True
            self._timers[key] = timer
            timer.start()

    def clear(self, click: PathClick) -> None:
        """Take down the message an earlier click left, if one is up."""
        with self._lock:
            if self._cancel((click.scene_id, click.element_id)):
                self._write(click, "")

    def _expire(self, click: PathClick) -> None:
        key = click.scene_id, click.element_id
        with self._lock:
            # A later message has a timer of its own and stays up.
            if self._timers.get(key) is not threading.current_thread():
                return
            del self._timers[key]
            self._write(click, "")

    def _cancel(self, key: tuple[str, str]) -> bool:
        timer = self._timers.pop(key, None)
        if timer is None:
            return False
        timer.cancel()
        return True

    def _write(self, click: PathClick, words: str) -> bool:
        """Write the field; return whether the terminal is still there to show it."""
        update = SetProperty(click.scene_id, click.element_id, "notice", words)
        try:
            # Anyone may write an element nobody owns, and it still shows why.
            with self._display.write_lock() if click.bound else nullcontext():
                if not click.current:
                    return False
                held = self._display.owner_of(click.scene_id, click.element_id)
                self._display.apply(Scope.on_behalf_of(held or _UNOWNED), update)
        except (LookupError, HubOwnershipError):
            # The terminal was closed or changed hands while its path was looked up.
            logger.debug("terminal message dropped: element %s", click.element_id)
            return False
        self._replicator.mark_dirty(click.scene_id)
        return True
