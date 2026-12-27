"""Which open descriptors the next program image receives."""

from __future__ import annotations

import fcntl
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from collections.abc import Iterable


@final
class Inheritance:
    """Set or clear close-on-exec, the only descriptor flag there is."""

    @staticmethod
    def keep(descriptors: Iterable[int]) -> None:
        """Leave ``descriptors`` open across ``exec``."""
        for fd in descriptors:
            fcntl.fcntl(fd, fcntl.F_SETFD, 0)

    @staticmethod
    def withhold(descriptors: Iterable[int]) -> None:
        """Close ``descriptors`` at ``exec``, so no other program holds them."""
        for fd in descriptors:
            fcntl.fcntl(fd, fcntl.F_SETFD, fcntl.FD_CLOEXEC)
