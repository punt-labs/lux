"""SettingsStore -- every choice the person made, and keeping them on disk."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.display.settings.choice import Choice
from punt_lux.display.settings.earlier_font_scale import EarlierFontScale
from punt_lux.display.settings.saved_settings import SavedSettings

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.settings.setting import Setting
    from punt_lux.display.settings.settings_file import SettingsFile

__all__ = ["SettingsStore"]


class _Restorable(Protocol):
    """The part of a choice the store drives when it reads the file."""

    def restore(self, saved: object) -> None: ...


@final
class SettingsStore:
    """Hand out one :class:`Choice` per setting, holding what was saved for it.

    Nothing is read or written until :meth:`keep_in` names a file, so a render
    loop that never opens a window touches no file.
    """

    _choices: dict[str, _Restorable]
    _families: tuple[str, ...]
    _saved: SavedSettings
    __slots__ = ("_choices", "_families", "_saved")

    def __new__(cls, clock: Callable[[], float] = time.monotonic) -> Self:
        self = super().__new__(cls)
        self._choices = {}
        self._families = ()
        self._saved = SavedSettings(clock)
        return self

    def choice[T: (bool, float, str)](self, setting: Setting[T]) -> Choice[T]:
        """Return the choice for ``setting``, holding what was saved for it.

        One handed out after the file is opened is restored all the same.
        """
        choice = Choice(setting, self._saved.choose)
        self._choices[setting.key] = choice
        self._restore(setting.key)
        return choice

    def claim(self, prefix: str) -> None:
        """Treat every key starting ``prefix`` as a setting, chosen yet or not."""
        self._families = (*self._families, prefix)

    def keep_in(self, file: SettingsFile, record_error: ErrorRecorder) -> None:
        """Restore what ``file`` holds, and save every later choice to it."""
        self._saved.open(file, record_error)
        for key in self._choices:
            self._restore(key)

    def report_unknown(self) -> None:
        """Warn of each key in the file that is no setting, so has no effect."""
        for key in self._held().keys() - self._choices.keys():
            if not key.startswith(self._families):
                self._saved.report(
                    f"{key} is not a setting of this Display; ignoring it"
                )

    def retry_if_due(self) -> None:
        """Try a save that failed again, once its wait is over."""
        self._saved.retry_if_due()

    def save_owed(self) -> None:
        """Try a save that failed once more now: there is no later to wait for."""
        self._saved.save_owed()

    def _held(self) -> dict[str, object]:
        """Return what was saved, a key an earlier version used put as today's."""
        return EarlierFontScale.as_size(self._saved.held())

    def _restore(self, key: str) -> None:
        held = self._held()
        if key not in held:
            return
        try:
            self._choices[key].restore(held[key])
        except ValueError as exc:
            self._saved.report(f"{exc}; using the default")
