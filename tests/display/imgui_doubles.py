"""A fake of the slice of ImGui the Display's own windows use."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

__all__ = ["FakeImGui", "FloatBorderCalls"]


def _point(x: float, y: float) -> Any:
    return SimpleNamespace(x=x, y=y)


class _Ignored:
    """A draw list that accepts the title rule and records nothing."""

    def add_rect_filled(self, *_args: object) -> None:
        """Accept a filled rect."""

    def push_clip_rect(self, *_args: object, **_kwargs: object) -> None:
        """Accept a clip push."""

    def pop_clip_rect(self) -> None:
        """Accept a clip pop."""

    def add_line(self, *_args: object) -> None:
        """Accept a line."""


class FloatBorderCalls:
    """What a floating frame's border asks of ImGui, accepted and ignored."""

    ImVec2 = staticmethod(_point)

    def get_window_pos(self) -> Any:
        """Return a window at the origin."""
        return SimpleNamespace(x=0.0, y=0.0)

    def get_window_size(self) -> Any:
        """Return a fixed window extent."""
        return SimpleNamespace(x=400.0, y=300.0)

    def get_window_width(self) -> float:
        """Return a fixed window width."""
        return 400.0

    @staticmethod
    def get_font_size() -> float:
        """Return a fixed text height."""
        return 14.0

    def get_frame_height(self) -> float:
        """Return a fixed title bar height."""
        return 18.0

    def get_window_draw_list(self) -> Any:
        """Return a draw list that records nothing."""
        return _Ignored()

    def get_color_u32(self, _colour: Any) -> int:
        """Return a packed colour."""
        return 0

    def push_style_color(self, *_args: object) -> None:
        """Accept a colour push."""

    def pop_style_color(self, *_args: object) -> None:
        """Accept a colour pop."""

    def push_style_var(self, *_args: object) -> None:
        """Accept a style push."""

    def pop_style_var(self, *_args: object) -> None:
        """Accept a style pop."""


class FakeImGui:
    """The slice of ImGui the window uses; records text and the window stack."""

    Cond_ = SimpleNamespace(first_use_ever=SimpleNamespace(value=4))
    WindowFlags_ = SimpleNamespace(
        no_collapse=SimpleNamespace(value=32),
        always_auto_resize=SimpleNamespace(value=64),
    )

    def __init__(self, *, close_button: bool = False) -> None:
        self.depth = 0
        self.titles: list[str] = []
        self.texts: list[str] = []
        self._close_button = close_button

    def set_next_window_size(self, _size: Any, _cond: int) -> None:
        pass

    def begin(self, title: str, p_open: bool, _flags: int) -> tuple[bool, bool]:
        self.depth += 1
        self.titles.append(title)
        return True, p_open and not self._close_button

    def end(self) -> None:
        self.depth -= 1

    def text(self, value: str) -> None:
        self.texts.append(value)

    def separator(self) -> None:
        pass
