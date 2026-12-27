"""PointSteps -- a text size somebody chose, and the one-point steps from it."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from punt_lux.display.settings import Choice
    from punt_lux.display.settings.setting import NumberSetting

__all__ = ["PointSteps"]


@final
class PointSteps:
    """Hold the choice of one size in points, and move it inside its range."""

    _STEP: ClassVar[float] = 1.0

    _size: Choice[float]
    _setting: NumberSetting
    __slots__ = ("_setting", "_size")

    def __new__(cls, size: Choice[float], setting: NumberSetting) -> Self:
        """Step ``size``, the choice kept for ``setting``."""
        self = super().__new__(cls)
        self._size = size
        self._setting = setting
        return self

    @property
    def points(self) -> float:
        """The size chosen."""
        return self._size.value

    @property
    def scale(self) -> float:
        """The size chosen as a multiple of the default size."""
        return self._size.value / self._setting.default

    @property
    def can_grow(self) -> bool:
        """Whether a size one step larger is allowed."""
        return self._size.value + self._STEP <= self._setting.high

    @property
    def can_shrink(self) -> bool:
        """Whether a size one step smaller is allowed."""
        return self._size.value - self._STEP >= self._setting.low

    @property
    def is_default(self) -> bool:
        """Whether the size is the one in force when nobody has chosen."""
        return self._size.value == self._setting.default

    def grow(self) -> None:
        """Take on a size one point larger, up to the largest."""
        self.choose(self._size.value + self._STEP)

    def shrink(self) -> None:
        """Take on a size one point smaller, down to the smallest."""
        self.choose(self._size.value - self._STEP)

    def reset(self) -> None:
        """Take on the default size."""
        self.choose(self._setting.default)

    def choose(self, points: float) -> None:
        """Take on ``points``, or the end of the range it lies beyond."""
        self._size.choose(self._setting.nearest(points))
