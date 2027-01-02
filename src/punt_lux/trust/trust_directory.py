"""The folder of saved endpoints and device credentials shared with lux-trust."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Literal, Self, cast, final

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["TrustDirectory"]


@final
class TrustDirectory:
    """Answer what enrollment has left in one trust folder."""

    __slots__ = ("_path",)
    _path: Path

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._path = path
        return self

    @property
    def path(self) -> Path:
        """Return the folder itself."""
        return self._path

    def endpoint(
        self, name: Literal["loopback.json", "display.json"]
    ) -> tuple[str, int] | None:  # None: that enrollment step never ran
        """Read a saved host and port.

        Raises:
            ValueError: The file is not a JSON object naming a host and a port.
        """
        path = self._path / name
        try:
            data: object = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError(
                f"{path}: invalid JSON; expected a UTF-8 JSON object"
            ) from exc
        if not isinstance(data, dict):
            raise ValueError(f"{path}: expected a JSON object")
        fields = cast("dict[str, object]", data)
        host, port = fields.get("host"), fields.get("port")
        if not isinstance(host, str) or not host.strip():
            raise ValueError(f"{path}: host must be a non-empty string")
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError(f"{path}: port must be an integer in 1-65535")
        return host, port

    def is_display_without_hub(self) -> bool:
        """Whether this machine holds the Display's key and no Hub key.

        Such a folder's ``display.json`` is the address the Display listens on,
        not one its Hub was enrolled to dial.

        Raises:
            OSError: A key's presence cannot be checked.
        """
        return self._holds("display.key") and not self._holds("hub.key")

    def _holds(self, name: str) -> bool:
        # lstat: a dangling link is a broken enrollment, not a missing one.
        # Path.exists would also read some failures as absence.
        try:
            (self._path / name).lstat()
        except FileNotFoundError:
            return False
        return True
