"""Heading sizes for imgui_md: each level visibly larger than the next."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, Self

if TYPE_CHECKING:
    from imgui_bundle import imgui_md

__all__ = ["MarkdownHeaders"]

# H1..H6 multiples of the body size; imgui_md's defaults (1.42 .. 1.05) leave
# H1 to H3 within a few pixels of each other.
_SIZE_FACTORS: Final = (2.0, 1.6, 1.3, 1.1, 1.05, 1.0)


class MarkdownHeaders:
    """The heading size ladder and its imgui_md wiring."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    @property
    def size_factors(self) -> tuple[float, ...]:
        """Return the H1..H6 multiples of the body size."""
        return _SIZE_FACTORS

    def apply_to(self, options: imgui_md.MarkdownOptions) -> None:
        """Write the ladder into ``options``.

        imgui_md exposes the factors as a read-only array view with no setter, so
        each level is assigned in place.
        """
        factors = options.font_options.header_size_factors
        for level, factor in enumerate(_SIZE_FACTORS):
            factors[level] = factor
