"""One checkout's browsing state: held in memory, saved when it can be."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Self, final

from .browser_state import BrowserState
from .checkout_view import CheckoutView
from .trouble_log import TroubleLog

__all__ = ["RememberedView"]

logger = logging.getLogger(__name__)


@final
class RememberedView:
    """Keep the person's choice even while the state file fails.

    A choice made while the file cannot be read or written stays in memory and
    is saved by a later ``flush``. ``BrowserState`` refuses to write over a file
    it cannot read, so nothing unread is ever replaced.
    """

    _state: BrowserState
    _checkout: Path
    _view: CheckoutView
    _is_known: bool  # the view came from the file, or from the person
    _is_unsaved: bool
    _reading: TroubleLog
    _saving: TroubleLog
    __slots__ = (
        "_checkout",
        "_is_known",
        "_is_unsaved",
        "_reading",
        "_saving",
        "_state",
        "_view",
    )

    def __new__(cls, state: BrowserState, checkout: Path) -> Self:
        """Remember ``checkout`` in ``state``; nothing is read yet."""
        self = super().__new__(cls)
        self._state = state
        self._checkout = checkout
        self._view = CheckoutView()
        self._is_known = False
        self._is_unsaved = False
        self._reading = TroubleLog(logger, "Saved state not read")
        self._saving = TroubleLog(
            logger,
            "Choice not saved, will retry; until then a restart may restore "
            "the earlier one",
        )
        return self

    @property
    def is_known(self) -> bool:
        """Report whether the view is more than the stand-in for an unread file."""
        return self._is_known

    @property
    def view(self) -> CheckoutView:
        """Return what is remembered, reading the file until that has worked."""
        if not self._is_known:
            try:
                self._view = self._state.view(self._checkout)
                self._is_known = True
                self._reading.worked()
            except OSError as error:
                self._reading.failed(error)
        return self._view

    def keep(self, view: CheckoutView) -> None:
        """Remember ``view``, in memory at once and in the file when it can be."""
        if view == self.view and self._is_known:
            return
        self._view = view
        self._is_known = self._is_unsaved = True
        self.flush()

    def flush(self) -> None:
        """Save a choice the file does not hold yet."""
        if not self._is_unsaved:
            return
        try:
            self._state.save(self._checkout, self._view)
        except OSError as error:
            self._saving.failed(error)
        else:
            self._is_unsaved = False
            self._saving.worked()
