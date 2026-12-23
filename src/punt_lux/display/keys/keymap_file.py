"""KeymapFile -- the user's ``keymap.toml`` read into a KeyLayout, refusals reported."""

from __future__ import annotations

import tomllib
from typing import TYPE_CHECKING, Self, cast, final

from punt_lux.display.keys.key_layout import KeyLayout, Refusal
from punt_lux.kernel.home_paths import LuxHome

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.keys.chord import Platform

__all__ = ["KeymapFile"]


@final
class KeymapFile:
    """Own where the keymap file is and how it is read.

    The file is TOML. Each entry under ``[keys]`` names an action and gives its
    chord; an action left out keeps its default::

        [keys]
        new-terminal = "Mod+K"
        toggle-float = "Mod+Alt+T"

    A file that is missing is no error. An entry that cannot be taken, or a file
    that cannot be read, goes to the Display's error list and the defaults stay.
    """

    _path: Path
    __slots__ = ("_path",)

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._path = path
        return self

    @classmethod
    def at_home(cls) -> Self:
        """Return the file in the user's Lux directory."""
        return cls(LuxHome.resolve().root / "keymap.toml")

    def layout(self, platform: Platform, record_error: ErrorRecorder) -> KeyLayout:
        """Return the layout this file makes on ``platform``, reporting refusals."""
        layout = self._read(platform)
        for refusal in layout.refusals:
            record_error("warning", refusal.message(), str(self._path))
        return layout

    def _read(self, platform: Platform) -> KeyLayout:
        if not self._path.exists():
            return KeyLayout.defaults(platform)
        try:
            data = tomllib.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            unread = Refusal(self._path.name, f"cannot read the file ({exc})")
            return KeyLayout.defaults(platform).refusing([unread])
        table = data.get("keys", {})
        stray = [
            Refusal(name, "not a section of the keymap; bindings go under [keys]")
            for name in data
            if name != "keys"
        ]
        entries: dict[str, object] = {}
        if isinstance(table, dict):
            entries = cast("dict[str, object]", table)
        else:
            stray.append(Refusal("keys", 'must be a table of action = "chord"'))
        return KeyLayout.requested(platform, entries).refusing(stray)
