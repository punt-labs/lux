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


class _KeyGlfw:
    """A libglfw holding one key callback, as the backend leaves it."""

    def __init__(self, seen: list[tuple[str, int]]) -> None:
        signature = ctypes.CFUNCTYPE(None, ctypes.c_void_p, *[ctypes.c_int] * 4)

        def backend(_w: int, key: int, _s: int, _a: int, _m: int) -> None:
            seen.append(("backend", key))

        self.installed: Any = signature(backend)
        self.glfwSetKeyCallback = self._setter()

    def _setter(self) -> Any:
        def call(_window: object, callback: Any) -> int | None:
            previous, self.installed = self.installed, callback
            return ctypes.cast(previous, ctypes.c_void_p).value

        return call


def test_keys_are_observed_before_the_callback_already_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[tuple[str, int]] = []
    library = _KeyGlfw(seen)
    backend = library.installed  # kept alive, as its owner keeps it

    def load(_name: str, mode: int = 0) -> _KeyGlfw:
        return library

    def observe(key: int, _action: int) -> None:
        seen.append(("observed", key))

    monkeypatch.setattr(ctypes, "CDLL", load)

    callback = GlfwWindow(1).observe_keys(observe)
    library.installed(None, 257, 0, 1, 0)

    assert seen == [("observed", 257), ("backend", 257)]
    assert callback is library.installed
    assert backend is not None
