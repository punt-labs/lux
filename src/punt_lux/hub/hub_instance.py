"""HubInstance -- the instance ID a Hub keeps across restarts."""

from __future__ import annotations

import logging
import os
import tempfile
import uuid
from pathlib import Path
from typing import Self, final

__all__ = ["HubInstance"]

logger = logging.getLogger(__name__)

_ID_FILE = "hub-instance-id"


@final
class HubInstance:
    """A persistent random ID in a Hub's state directory, made on first use.

    A ``HubId`` changes with the process, and one host may run several Hubs.
    Each has its own state directory, so the ID tells a restarted Hub from its
    neighbour. It is not a credential: it proves nothing about who owns a
    connection, which stays the connect gates' decision.
    """

    _path: Path
    __slots__ = ("_path",)

    def __new__(cls, state_dir: Path) -> Self:
        self = super().__new__(cls)
        self._path = state_dir / _ID_FILE
        return self

    def instance_id(self) -> str:
        """Return the stored ID, or ``""`` when it cannot be kept."""
        try:
            if not self._path.exists():
                self._create()
            return self._path.read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            logger.warning("Hub instance ID unavailable: %s", self._path, exc_info=True)
            return ""

    def _create(self) -> None:
        """Publish a whole ID at once; the first writer's stands."""
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=self._path.parent, prefix=_ID_FILE)
        draft = Path(name)
        try:
            with os.fdopen(handle, "w", encoding="ascii") as stream:
                stream.write(uuid.uuid4().hex)
            os.link(draft, self._path)
        except FileExistsError:
            pass
        finally:
            draft.unlink(missing_ok=True)
