"""Choice -- the value one setting has now, and where a new one is sent."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.settings.setting import Setting

__all__ = ["Choice"]


@final
class Choice[T: (bool, float, str)]:
    """The value in force for one setting: the person's, else the default.

    It is the only holder of that value, so whoever applies the setting reads it
    here rather than keeping a copy.
    """

    _setting: Setting[T]
    _keep: Callable[[str, T], None]
    _value: T
    __slots__ = ("_keep", "_setting", "_value")

    def __new__(cls, setting: Setting[T], keep: Callable[[str, T], None]) -> Self:
        """Start at the default; ``keep`` hears of every value somebody chooses."""
        self = super().__new__(cls)
        self._setting = setting
        self._keep = keep
        self._value = setting.default
        return self

    @property
    def value(self) -> T:
        """Return the value in force."""
        return self._value

    def restore(self, saved: object) -> None:
        """Take on a saved value without choosing it again.

        Raises:
            ValueError: ``saved`` is not a value of this setting.
        """
        self._value = self._setting.accept(saved)

    def choose(self, value: T) -> None:
        """Take on the value somebody chose, and have it kept."""
        self._value = value
        self._keep(self._setting.key, value)
