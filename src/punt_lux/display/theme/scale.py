"""Scale -- the desktop's scale and Lux's font size, applied to Lux's own sizes."""

from __future__ import annotations

from typing import ClassVar, Protocol, Self, final

__all__ = ["Scale", "ScaledStyle"]


class ScaledStyle(Protocol):
    """The two factors ImGui draws its text at."""

    @property
    def font_scale_dpi(self) -> float:
        """The desktop's scale; 1.0 where the system scales the framebuffer."""
        ...

    @property
    def font_scale_main(self) -> float:
        """Lux's font size setting."""
        ...


@final
class Scale:
    """Turn a size designed at scale 1 into the size to draw.

    ImGui scales text by both factors itself, so only bars, borders and
    spacing go through here.
    """

    _factor: ClassVar[float] = 1.0

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @classmethod
    def follow(cls, style: ScaledStyle) -> None:
        """Take the factors of ``style``."""
        cls._factor = style.font_scale_dpi * style.font_scale_main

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
