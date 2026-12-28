"""The callback id of a terminal menu entry, as both ends of the menu spell it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True, slots=True)
class LauncherCallback:
    """What one terminal menu entry starts; an empty launcher is the login shell.

    The daemon registers entries under these ids and the Display reads them,
    possibly at different versions, so the spellings are a wire contract.
    """

    launcher: str = ""
    _SHELL_ID: ClassVar[str] = "terminal"
    _PREFIX: ClassVar[str] = "launcher:"  # so no name can take the shell's id

    @property
    def callback_id(self) -> str:
        """Return the id the entry is registered under."""
        return f"{self._PREFIX}{self.launcher}" if self.launcher else self._SHELL_ID

    @classmethod
    def is_named(cls, callback_id: str) -> bool:
        """Only a named launcher can move out of the shell's menu."""
        return callback_id.startswith(cls._PREFIX) and len(callback_id) > len(
            cls._PREFIX
        )

    @classmethod
    def owns(cls, callback_id: str) -> bool:
        """Return whether ``callback_id`` is an entry that starts a terminal."""
        return callback_id == cls._SHELL_ID or callback_id.startswith(cls._PREFIX)

    @classmethod
    def parse(cls, callback_id: str) -> LauncherCallback:
        """Read an id back.

        Raises:
            ValueError: The id is not one that starts a terminal.
        """
        if not cls.owns(callback_id):
            msg = f"not a terminal callback id: {callback_id!r}"
            raise ValueError(msg)
        if callback_id == cls._SHELL_ID:
            return cls()
        return cls(callback_id.removeprefix(cls._PREFIX))
