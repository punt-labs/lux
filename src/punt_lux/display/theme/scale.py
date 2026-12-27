"""Scale -- the desktop's scale and Lux's font size, applied to Lux's own sizes."""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, ClassVar, Protocol, Self, final

if TYPE_CHECKING:
    from collections.abc import Generator

__all__ = ["Scale", "ScaledStyle"]


class ScaledStyle(Protocol):
    """The factor ImGui draws all its text at."""

    @property
    def font_scale_dpi(self) -> float:
        """The desktop's scale; 1.0 where the system scales the framebuffer."""
        ...


@final
class Scale:
    """Turn a size designed at scale 1 into the size to draw.

    Text has its own size and ImGui scales it by the desktop's factor, so only
    bars, borders and spacing go through here.
    """

    _factor: ClassVar[float] = 1.0

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @classmethod
    def follow(cls, style: ScaledStyle, text: float = 1.0) -> None:
        """Take the desktop's factor from ``style``.

        ``text`` is the interface's text size as a multiple of its default size.
        """
        cls._factor = style.font_scale_dpi * text

    @classmethod
    def factor(cls) -> float:
        """Return the factor in force."""
        return cls._factor

    @classmethod
    @contextmanager
    def at(cls, factor: float) -> Generator[None]:
        """Turn sizes at ``factor`` for a ``with`` block."""
        worn = cls._factor
        cls._factor = factor
        try:
            yield
        finally:
            cls._factor = worn

    @classmethod
    def px(cls, size: float) -> float:
        """Return ``size`` in whole pixels at the worn scale; zero stays zero."""
        if not size:
            return 0.0
        return float(max(1, int(size * cls._factor + 0.5)))

    @classmethod
    def pair(cls, x: float, y: float) -> tuple[float, float]:
        """Return a padding or spacing at the worn scale."""
        return (cls.px(x), cls.px(y))
