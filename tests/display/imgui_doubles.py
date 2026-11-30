"""A fake of the slice of ImGui the Display's own windows use."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

__all__ = ["FakeImGui"]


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
