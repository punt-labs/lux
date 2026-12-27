"""GlfwWindow reports its placement as (x, y, width, height) from the live library."""

from __future__ import annotations

import ctypes
from typing import Any

import pytest

from punt_lux.display.glfw_window import GlfwWindow


class _FakeGlfw:
    """A libglfw whose window sits at (11, 22) and measures 333 by 444."""

    def __init__(self, _name: str, mode: int = 0) -> None:
        self.glfwGetWindowPos = self._write(11, 22)
        self.glfwGetWindowSize = self._write(333, 444)
        self.glfwGetWindowAttrib = self._attrib
        self.glfwGetCurrentContext = self._current

    @staticmethod
    def _attrib(window: Any, attrib: int) -> int:
        """Window 1 has the focus; GLFW_FOCUSED is the attribute that says so."""
        return int(window.value == 1 and attrib == 0x00020001)

    @staticmethod
    def _current() -> int:
        """Window 1's context is current on this thread."""
        return 1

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


@pytest.mark.parametrize(("address", "focused"), [(1, True), (2, False)])
def test_is_focused_reads_glfws_focus_attribute(
    monkeypatch: pytest.MonkeyPatch, address: int, *, focused: bool
) -> None:
    monkeypatch.setattr(ctypes, "CDLL", _FakeGlfw)

    assert GlfwWindow(address).is_focused() is focused


@pytest.mark.parametrize(("address", "current"), [(1, True), (2, False)])
def test_is_current_asks_for_this_threads_context(
    monkeypatch: pytest.MonkeyPatch, address: int, *, current: bool
) -> None:
    monkeypatch.setattr(ctypes, "CDLL", _FakeGlfw)

    assert GlfwWindow(address).is_current() is current
