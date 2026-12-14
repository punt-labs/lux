"""TitleBarWidth — the narrowest popup width that shows a whole title."""

from __future__ import annotations

from typing import Self, final

__all__ = ["TitleBarWidth"]


@final
class TitleBarWidth:
    """Measured title-bar parts of an ImGui popup, in pixels.

    ImGui sizes a popup to its content and ignores the title bar, so a title
    wider than the content is clipped. The popup must be at least as wide as
    the title text, the close button, and the padding around them.
    """

    _text_width: float
    _close_button_width: float
    _frame_padding_x: float
    _inner_spacing_x: float

    def __new__(
        cls,
        text_width: float,
        close_button_width: float,
        frame_padding_x: float,
        inner_spacing_x: float,
    ) -> Self:
        for name, value in (
            ("text_width", text_width),
            ("close_button_width", close_button_width),
            ("frame_padding_x", frame_padding_x),
            ("inner_spacing_x", inner_spacing_x),
        ):
            if value < 0.0:
                msg = f"{name} must not be negative: {value}"
                raise ValueError(msg)
        self = super().__new__(cls)
        self._text_width = text_width
        self._close_button_width = close_button_width
        self._frame_padding_x = frame_padding_x
        self._inner_spacing_x = inner_spacing_x
        return self

    def minimum(self) -> float:
        """Return the smallest popup width that does not clip the title."""
        return (
            2.0 * self._frame_padding_x
            + self._text_width
            + self._inner_spacing_x
            + self._close_button_width
        )
