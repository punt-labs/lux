"""PictureError -- a picture that cannot be turned into a texture."""

from __future__ import annotations

from typing import final

__all__ = ["PictureError"]


@final
class PictureError(Exception):
    """Say why a picture cannot be shown: unreadable, too large or refused."""
