"""Palette -- the colour of every part of the Display, per theme."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Self

__all__ = ["Palette", "Rgba"]


@dataclass(frozen=True, slots=True)
class Rgba:
    """A colour as four floats in 0..1."""

    red: float
    green: float
    blue: float
    alpha: float

    @classmethod
    def of(cls, rgb: int, alpha: float = 1.0) -> Self:
        """Return the colour written ``0xRRGGBB``, at ``alpha``."""
        red, green, blue = rgb.to_bytes(3, "big")
        return cls(red / 255, green / 255, blue / 255, alpha)

    def as_tuple(self) -> tuple[float, float, float, float]:
        """Return the colour in the order ImGui takes it."""
        return (self.red, self.green, self.blue, self.alpha)

    @property
    def bytes(self) -> tuple[int, int, int]:
        """Return the colour channels as 0..255, without the alpha."""
        return (
            round(self.red * 255),
            round(self.green * 255),
            round(self.blue * 255),
        )

    def faded(self, alpha: float) -> Self:
        """Return the same colour at ``alpha``."""
        return type(self)(self.red, self.green, self.blue, alpha)


@dataclass(frozen=True, slots=True)
class Palette:
    """One colour for each role a part of the screen plays."""

    desktop: Rgba  # behind the frames
    bar: Rgba  # menu bar and dock bar
    frame: Rgba  # tiled frame
    floating: Rgba  # floating frame, menu, popup
    title: Rgba  # title bar of a floating frame
    text: Rgba
    dim: Rgba
    hairline: Rgba
    border: Rgba  # unselected
    ink: Rgba  # selected border and primary fill
    on_ink: Rgba
    hover: Rgba  # hover, buttons, inputs, hover chip
    header: Rgba  # table header
    alt_row: Rgba
    ok: Rgba
    warning: Rgba
    link: Rgba
    error: Rgba
    control: Rgba  # edge of a field, button or box, and the slider's grab
    ray: Rgba  # the idle logo's rays; alpha scales their strength
    glow: Rgba  # the idle logo's glow; alpha scales its strength
    shadow: Rgba  # under a floating frame or menu
    veil: Rgba  # over everything behind a dialog
    code: Rgba  # behind a code block
    chip: Rgba  # a Room's chip in the dock bar
    extra_series: tuple[Rgba, ...]  # a plot's colours after the first four

    @property
    def series(self) -> tuple[Rgba, ...]:
        """Return a plot's series colours, in the order series take them."""
        return (self.link, self.ok, self.warning, self.error, *self.extra_series)

    def border_for(self, *, is_selected: bool) -> Rgba:
        """Return the border colour of a selected or an unselected frame."""
        return self.ink if is_selected else self.border

    @classmethod
    def dark(cls) -> Self:
        """Return the light-on-dark colours."""
        return cls(
            desktop=Rgba.of(0x0D0D0D),
            bar=Rgba.of(0x141414),
            frame=Rgba.of(0x161616),
            floating=Rgba.of(0x1F1F1F),
            title=Rgba.of(0x262626),
            text=Rgba.of(0xECECEC),
            dim=Rgba.of(0x9C9C9C),
            hairline=Rgba.of(0x2C2C2C),
            border=Rgba.of(0x3A3A3A),
            ink=Rgba.of(0xF2F2F2),
            on_ink=Rgba.of(0x111111),
            hover=Rgba.of(0x262626),
            header=Rgba.of(0x1F1F1F),
            alt_row=Rgba.of(0x1A1A1A),
            ok=Rgba.of(0x7FD18C),
            warning=Rgba.of(0xE0B15A),
            link=Rgba.of(0x8AB4F8),
            error=Rgba.of(0xFF8A80),
            control=Rgba.of(0x6E6E6E),
            ray=Rgba.of(0xFFB34D),
            glow=Rgba.of(0xFF9933),
            shadow=Rgba.of(0x000000, 0.6),
            veil=Rgba.of(0x000000, 0.28),
            code=Rgba.of(0x0D0D0D),
            chip=Rgba.of(0x2C2C2C),
            extra_series=tuple(
                map(
                    Rgba.of,
                    (0xC58AF9, 0x4DD0E1, 0xF06EC0, 0x6370D8, 0xA1887F, 0xE8E8E8),
                )
            ),
        )

    @classmethod
    def light(cls) -> Self:
        """Return the dark-on-light colours."""
        return cls(
            desktop=Rgba.of(0xE9E9E9),
            bar=Rgba.of(0xF8F8F8),
            frame=Rgba.of(0xFFFFFF),
            floating=Rgba.of(0xFFFFFF),
            title=Rgba.of(0xF0F0F0),
            text=Rgba.of(0x111111),
            dim=Rgba.of(0x555555),
            hairline=Rgba.of(0xE5E5E5),
            border=Rgba.of(0xC4C4C4),
            ink=Rgba.of(0x111111),
            on_ink=Rgba.of(0xFFFFFF),
            hover=Rgba.of(0xF0F0F0),
            header=Rgba.of(0xF8F8F8),
            alt_row=Rgba.of(0xFAFAFA),
            ok=Rgba.of(0x1A7F37),
            warning=Rgba.of(0x8A5A00),
            link=Rgba.of(0x0B57D0),
            error=Rgba.of(0xB3261E),
            control=Rgba.of(0x8F8F8F),
            ray=Rgba.of(0x8A5A00),
            glow=Rgba.of(0xFF9933, 0.2),
            shadow=Rgba.of(0x000000, 0.18),
            veil=Rgba.of(0x000000, 0.28),
            code=Rgba.of(0xF0F0F0),
            chip=Rgba.of(0xE5E5E5),
            extra_series=tuple(
                map(
                    Rgba.of,
                    (0x7B3FD1, 0x0097A7, 0xC2187A, 0xE8710A, 0x5F6368, 0x1A1A7A),
                )
            ),
        )
