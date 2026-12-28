"""A real small picture, for tests that stand in for the Display's answer."""

from __future__ import annotations

from punt_lux.display.connection.raw_frame import RawFrame
from punt_lux.wire.operations.display_probe import Screenshot

__all__ = ["picture", "picture_payload"]


def picture() -> Screenshot:
    """Return a 4x2 picture of a red screen."""
    return RawFrame(4, 2, bytes([255, 0, 0, 255]) * 8).screenshot()


def picture_payload() -> dict[str, object]:
    """Return the Display's reply payload for :func:`picture`."""
    return picture().model_dump(exclude={"kind"})
