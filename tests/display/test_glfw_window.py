"""GlfwWindow reports its placement as (x, y, width, height) from the live library."""

from __future__ import annotations

import ctypes
from typing import TYPE_CHECKING, Any

from punt_lux.display.glfw_window import GlfwWindow

if TYPE_CHECKING:
    import pytest


class _FakeGlfw:
    """A libglfw whose window sits at (11, 22) and measures 333 by 444."""

    def __init__(self, _name: str, mode: int = 0) -> None:
        self.glfwGetWindowPos = self._write(11, 22)
        self.glfwGetWindowSize = self._write(333, 444)

    @staticmethod
    def _write(first: int, second: int) -> Any:
        def call(_window: object, one: Any, two: Any) -> None:
            one._obj.value = first
            two._obj.value = second

        return call


def test_placement_orders_position_before_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ctypes, "CDLL", _FakeGlfw)
    assert GlfwWindow(1).placement() == (11, 22, 333, 444)
