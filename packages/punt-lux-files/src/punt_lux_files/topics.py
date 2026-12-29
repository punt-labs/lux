"""The topics a browser's frame publishes on."""

from __future__ import annotations

from enum import StrEnum

__all__ = ["Topic"]


class Topic(StrEnum):
    """One kind of click in a browser's frame."""

    CHOSE = "files.chose"
    TOGGLED = "files.toggled"
    LINK = "files.link"
    BACK = "files.back"
    FORWARD = "files.forward"
    REMOVE = "files.remove"
