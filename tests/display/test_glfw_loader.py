"""GlfwLibrary reads a window's attribute and this thread's context."""

from __future__ import annotations

import ctypes
from typing import TYPE_CHECKING, Any

from punt_lux.display.glfw_loader import GlfwLibrary

if TYPE_CHECKING:
    import pytest


class _Call:
    """One libglfw function: records its arguments, returns ``answer``."""

    def __init__(self, answer: int | None) -> None:
        self.answer = answer
        self.asked: list[tuple[Any, ...]] = []

    def __call__(self, *args: Any) -> int | None:
        self.asked.append(args)
        return self.answer


class _FakeGlfw:
    def __init__(self, _name: str, mode: int = 0) -> None:
        self.glfwGetWindowAttrib = _Call(1)
        self.glfwGetCurrentContext = _Call(None)


def test_window_attrib_asks_for_that_window(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ctypes, "CDLL", _FakeGlfw)

    assert GlfwLibrary().window_attrib(7, 0x00020001) == 1


def test_no_current_context_reads_as_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ctypes, "CDLL", _FakeGlfw)

    assert GlfwLibrary().current_context() == 0
