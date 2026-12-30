"""DisplayBusyError -- a request could not be made in time; none was sent."""

from __future__ import annotations

__all__ = ["DisplayBusyError"]


class DisplayBusyError(Exception):
    """A request could not be made in time, so nothing was sent.

    Not a failure of the display: another request of the same kind holds the
    dial, or a direct link is not taking writes. A liveness probe must not read
    it as a dead display.
    """
