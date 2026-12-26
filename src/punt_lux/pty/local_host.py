"""The name of the machine the terminals run on."""

from __future__ import annotations

import socket
from dataclasses import dataclass
from typing import Self


@dataclass(frozen=True, slots=True)
class LocalHost:
    """This machine's host name, known by its full and short forms."""

    name: str

    @classmethod
    def here(cls) -> Self:
        """Return the host this process runs on."""
        return cls(socket.gethostname())

    def is_called(self, name: str) -> bool:
        """Say whether ``name`` is this host's full or short name, in any case."""
        full = self.name.casefold()
        return name.casefold() in (full, full.partition(".")[0])
