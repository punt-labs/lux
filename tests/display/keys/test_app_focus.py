"""AppFocus reads the window's focus, and counts no window as active."""

from __future__ import annotations

from typing import ClassVar, Self

import pytest
from imgui_bundle import hello_imgui

from punt_lux.display.keys import app_focus
from punt_lux.display.keys.app_focus import AppFocus


class _Window:
    """A window that counts how often it is asked."""

    reads: ClassVar[list[int]] = []
    failure: ClassVar[type[Exception] | None] = None
    owns_window: ClassVar[bool] = True

    def __new__(cls, address: int) -> Self:
        if cls.failure is not None:
            cls.reads.append(address)
            raise cls.failure("no libglfw")
        return super().__new__(cls)

    def is_current(self) -> bool:
        return self.owns_window

    def is_focused(self) -> bool:
        self.reads.append(1)
        return False


@pytest.fixture
def window(monkeypatch: pytest.MonkeyPatch) -> type[_Window]:
    monkeypatch.setattr(hello_imgui, "get_glfw_window_address", lambda: 1)
    monkeypatch.setattr(app_focus, "GlfwWindow", _Window)
    monkeypatch.setattr(_Window, "reads", [])
    monkeypatch.setattr(_Window, "failure", None)
    monkeypatch.setattr(_Window, "owns_window", True)
    return _Window


def test_a_display_with_no_window_is_active() -> None:
    assert AppFocus().is_active()


def test_the_window_is_read_once_each_time_asked(window: type[_Window]) -> None:
    focus = AppFocus()

    assert [focus.is_active() for _ in range(2)] == [False] * 2
    assert len(window.reads) == 2


def test_an_unreachable_library_is_active_and_not_tried_again(
    window: type[_Window], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(window, "failure", OSError)
    focus = AppFocus()

    assert focus.is_active()
    assert focus.is_active()
    assert len(window.reads) == 1


@pytest.mark.parametrize("how", ["unreachable", "a second copy"])
def test_a_library_that_cannot_answer_is_warned_of_once(
    window: type[_Window],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    how: str,
) -> None:
    if how == "unreachable":
        monkeypatch.setattr(window, "failure", OSError)
    else:
        monkeypatch.setattr(window, "owns_window", False)
    focus = AppFocus()

    assert [focus.is_active() for _ in range(3)] == [True] * 3
    assert [record.levelname for record in caplog.records] == ["WARNING"]


def test_the_display_shares_one_reader() -> None:
    assert AppFocus.shared() is AppFocus.shared()
