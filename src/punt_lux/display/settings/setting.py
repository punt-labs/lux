"""The settings the Display keeps: each one's name, default and allowed values.

A setting is added here and nowhere else in this package: declare it, then give
its owner the store's :class:`~punt_lux.display.settings.choice.Choice` for it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, get_args

from punt_lux.display.point_size import PointSize
from punt_lux.wire.model.messages.menu import ThemeName

__all__ = [
    "ALWAYS_ON_TOP",
    "BORDERLESS",
    "FRAME_NAMES",
    "INTERFACE_FACE",
    "INTERFACE_SIZE",
    "OPACITY",
    "TERMINAL_FACE",
    "TERMINAL_SIZE",
    "THEME",
    "TILE_FRAMES",
    "NameSetting",
    "NumberSetting",
    "Setting",
    "SwitchSetting",
]


class Setting[T](Protocol):
    """One thing a person can choose."""

    @property
    def key(self) -> str:
        """The name the settings file gives it."""
        ...

    @property
    def default(self) -> T:
        """What is in force when nobody has chosen."""
        ...

    def accept(self, raw: object) -> T:
        """Return ``raw`` as a value of this setting.

        Raises:
            ValueError: ``raw`` is not one of the allowed values.
        """
        ...


@dataclass(frozen=True, slots=True)
class NameSetting:
    """A setting whose value is one of a few names."""

    key: str
    default: str
    names: tuple[str, ...]

    def accept(self, raw: object) -> str:
        """Return ``raw`` if it is one of the names, else raise ``ValueError``."""
        if isinstance(raw, str) and raw in self.names:
            return raw
        allowed = ", ".join(self.names)
        msg = f"{self.key} must be one of {allowed}, not {raw!r}"
        raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class SwitchSetting:
    """A setting that is on or off."""

    key: str
    default: bool

    def accept(self, raw: object) -> bool:
        """Return ``raw`` if it is true or false, else raise ``ValueError``."""
        if isinstance(raw, bool):
            return raw
        msg = f"{self.key} must be true or false, not {raw!r}"
        raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class NumberSetting:
    """A setting whose value is a number in a closed range."""

    key: str
    default: float
    low: float
    high: float

    def accept(self, raw: object) -> float:
        """Return ``raw`` if it is a number in range, else raise ``ValueError``."""
        if (
            isinstance(raw, int | float)
            and not isinstance(raw, bool)
            and self.low <= raw <= self.high
        ):
            return float(raw)
        msg = f"{self.key} must be from {self.low} to {self.high}, not {raw!r}"
        raise ValueError(msg)

    def nearest(self, value: float) -> float:
        """Return ``value``, or the end of the range it lies beyond."""
        return min(max(value, self.low), self.high)


THEME = NameSetting("theme", "dark", get_args(ThemeName))
TILE_FRAMES = SwitchSetting("tile_frames", default=True)
FRAME_NAMES = SwitchSetting("frame_names", default=True)
ALWAYS_ON_TOP = SwitchSetting("always_on_top", default=False)
BORDERLESS = SwitchSetting("borderless", default=False)
# Below a quarter the window could not be found again to raise it.
OPACITY = NumberSetting("opacity", 1.0, 0.25, 1.0)
INTERFACE_FACE = NameSetting("interface_face", "inter", ("inter", "system"))
INTERFACE_SIZE = NumberSetting(  # in points
    "interface_size", PointSize.INTERFACE.points, 7.0, 24.0
)
TERMINAL_FACE = NameSetting(
    "terminal_face", "jetbrains_mono", ("jetbrains_mono", "inconsolata", "system")
)
TERMINAL_SIZE = NumberSetting(  # in points
    "terminal_size", PointSize.TERMINAL.points, 6.0, 36.0
)
