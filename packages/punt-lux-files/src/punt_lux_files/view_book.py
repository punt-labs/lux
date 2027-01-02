"""The remembered view of every root Files has looked at."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Self, final

from .browser_state import BrowserState
from .remembered_view import RememberedView
from .trouble_log import TroubleLog

__all__ = ["ViewBook"]

logger = logging.getLogger(__name__)


@final
class ViewBook:
    """Hold one view per root, so a choice not yet saved is never forgotten."""

    _state: BrowserState
    _views: dict[Path, RememberedView]
    _is_complete: bool  # every saved opened root has been taken in
    _reading: TroubleLog
    __slots__ = ("_is_complete", "_reading", "_state", "_views")

    def __new__(cls, state: BrowserState) -> Self:
        """Keep the views in ``state``; nothing is read yet."""
        self = super().__new__(cls)
        self._state = state
        self._views = {}
        self._is_complete = False
        self._reading = TroubleLog(logger, "Opened folders not read")
        return self

    @property
    def is_complete(self) -> bool:
        """Report whether the opened roots are all known."""
        return self._is_complete

    def of(self, root: Path) -> RememberedView:
        """Return the one view of ``root``."""
        if root not in self._views:
            self._views[root] = RememberedView(self._state, root)
        return self._views[root]

    def opened(self) -> frozenset[Path]:
        """Return the roots opened by path, saving any choice still unsaved."""
        if not self._is_complete:
            try:
                for root in self._state.opened():
                    self.of(root)
            except OSError as error:
                self._reading.failed(error)
            else:
                self._is_complete = True
                self._reading.worked()
        for view in self._views.values():
            view.flush()
        return frozenset(
            root for root, view in self._views.items() if view.view.is_opened
        )
