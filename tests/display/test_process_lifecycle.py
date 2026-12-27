"""ProcessLifecycle: what each moment of the window's life means to the process."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import imgui_bundle
import pytest

from punt_lux.display import process_lifecycle
from punt_lux.display.connection.wake_gate import WakeGate
from punt_lux.display.process_lifecycle import ProcessLifecycle

if TYPE_CHECKING:
    from unittest.mock import Mock


class _Parts:
    """A lifecycle over doubles, with a shared call log to show the order."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[str] = []
        self.wake = MagicMock()
        self.thread = MagicMock()
        self.deadline = MagicMock()
        self.files = MagicMock()
        self.glfw: Mock = MagicMock()
        self.thread.stop.side_effect = lambda: self.calls.append("thread.stop")
        self.files.remove.side_effect = lambda: self.calls.append("files.remove")
        self.wake.close.side_effect = lambda: self.calls.append("wake.close")
        monkeypatch.setattr(process_lifecycle, "GlfwLibrary", lambda: self.glfw)
        self.params = MagicMock()
        self.params.app_shall_exit = False
        monkeypatch.setattr(
            imgui_bundle.hello_imgui, "get_runner_params", lambda: self.params
        )
        self.lifecycle = ProcessLifecycle(
            wake=self.wake,
            thread=self.thread,
            deadline=self.deadline,
            files=self.files,
        )


@pytest.fixture
def parts(monkeypatch: pytest.MonkeyPatch) -> _Parts:
    return _Parts(monkeypatch)


def test_the_window_opening_opens_the_wake_with_glfws_empty_event(
    parts: _Parts,
) -> None:
    parts.lifecycle.window_opened()

    parts.wake.open.assert_called_once_with(parts.glfw.post_empty_event)


def test_the_first_frame_stands_the_startup_deadline_down(parts: _Parts) -> None:
    parts.lifecycle.first_frame()

    parts.deadline.disarm.assert_called_once_with()


def test_a_failed_connection_thread_ends_the_display(parts: _Parts) -> None:
    parts.lifecycle.connections_failed(RuntimeError("selector died"))

    assert parts.params.app_shall_exit is True


def test_closing_closes_the_wake_then_stops_the_thread_then_removes_the_files(
    parts: _Parts,
) -> None:
    parts.lifecycle.window_opened()

    parts.lifecycle.window_closing()

    assert parts.calls == ["wake.close", "thread.stop", "files.remove"]


def test_closing_a_window_that_never_opened_still_stops_the_thread_and_files(
    parts: _Parts,
) -> None:
    parts.lifecycle.window_closing()

    assert parts.calls == ["wake.close", "thread.stop", "files.remove"]


def test_a_wake_after_closing_never_reaches_glfw(
    parts: _Parts, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The wake the thread still holds goes quiet when the window closes."""
    gate = WakeGate()
    lifecycle = ProcessLifecycle(
        wake=gate, thread=parts.thread, deadline=parts.deadline, files=parts.files
    )
    lifecycle.window_opened()
    gate.wake()
    lifecycle.window_closing()

    gate.wake()

    assert parts.glfw.post_empty_event.call_count == 1
