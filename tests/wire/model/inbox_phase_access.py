"""Test access to the open phase inside a ``BoundedInbox`` that is known to be open."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.hub.inbox_phase import OpenInbox

if TYPE_CHECKING:
    from punt_lux.hub.inbox_queue import BoundedInbox

__all__ = ["open_phase"]


def open_phase(inbox: BoundedInbox) -> OpenInbox:
    """Return ``inbox``'s phase, which must be open, so a test can reach its parts."""
    phase = inbox._phase
    assert isinstance(phase, OpenInbox)
    return phase
