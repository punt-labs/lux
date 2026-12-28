"""Every pause on terminal input, and the record that outlives the Display.

Keys typed while no Display ran reached nothing, and a new process cannot tell
whether there were any. So a terminal an earlier process showed starts paused:
it may hold part of a line whose rest was lost.
"""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, ClassVar, Self, cast, final

from punt_lux.display.terminal.input_hold import InputHold
from punt_lux.kernel.home_paths import LuxHome

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["InputPauses"]

logger = logging.getLogger(__name__)


@final
class InputPauses:
    """One shared pause, and one for each terminal an earlier Display showed.

    Terminals are known by the daemon's never-reused session ids.
    """

    _path: Path | None  # None keeps the record in memory only
    _earlier: frozenset[str]  # shown by processes before this one
    _names: dict[str, None]  # every name kept, least recently shown first
    _recorded: set[str]  # shown by this process
    _holds: dict[str, InputHold]
    _shared: InputHold  # one for all: typing can move between terminals
    __slots__ = ("_earlier", "_holds", "_names", "_path", "_recorded", "_shared")

    NOTICE = (
        "Typing is paused: Lux restarted, and keys pressed meanwhile were lost. "
        "Check the current line, then press Ctrl+Shift+Space to type again."
    )

    _LIMIT: ClassVar[int] = 1024

    def __new__(cls, path: Path | None) -> Self:
        self = super().__new__(cls)
        self._path = path
        self._names = dict.fromkeys(self._read(path))
        self._earlier = frozenset(self._names)
        self._recorded, self._holds = set(), {}
        self._shared = InputHold()
        return self

    @classmethod
    def at_home(cls) -> Self:
        """Return the record kept with the user's Display state."""
        return cls(LuxHome.resolve().root / "shown-terminals.json")

    @property
    def shared(self) -> InputHold:
        """Return the pause every terminal's input obeys."""
        return self._shared

    def hold_for(self, name: str) -> InputHold:
        """Return ``name``'s own pause, on already if an earlier process showed it.

        The same pause is returned for as long as this process runs, so a
        replaced replica neither loses it nor brings it back.
        """
        if (hold := self._holds.get(name)) is None:
            hold = self._holds[name] = InputHold()
            if name in self._earlier:
                hold.lose()
        return hold

    def record(self, name: str) -> None:
        """Note that ``name``'s screen is up; call before it can take input."""
        if name in self._recorded:
            return
        self._recorded.add(name)
        self._names.pop(name, None)
        self._names[name] = None
        while len(self._names) > self._LIMIT:
            del self._names[next(iter(self._names))]
        self._write()

    def _write(self) -> None:
        if (path := self._path) is None:
            return
        partial = path.with_suffix(".partial")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            partial.write_text(json.dumps(list(self._names)))
            partial.replace(path)
        except OSError:
            logger.warning(
                "a restarted Display will not pause these terminals", exc_info=True
            )

    @staticmethod
    def _read(path: Path | None) -> list[str]:
        if path is None:
            return []
        try:
            saved: object = json.loads(path.read_text())
        except FileNotFoundError:
            return []
        except (OSError, ValueError):
            logger.warning(
                "no record of shown terminals; none starts paused", exc_info=True
            )
            return []
        if not isinstance(saved, list):
            logger.warning("%s holds no list; no terminal starts paused", path)
            return []
        return [n for n in cast("list[object]", saved) if isinstance(n, str)]
