"""Unit tests for GlfwLibrary — the pure-ctypes libglfw resolver and wrapper.

``ctypes.CDLL`` and ``ctypes.util.find_library`` are mocked at their module
boundary so the tests run without a real libglfw installed or loaded: they
assert the soname resolution order, the ``None`` fallback, and that each thin
wrapper invokes the right ``glfwSetWindow*`` entry point.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import importlib.util
from importlib.machinery import ModuleSpec
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import MagicMock

from punt_lux.display.glfw_loader import GlfwLibrary

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _mock_ctypes(
    monkeypatch: pytest.MonkeyPatch, *, found: str | None
) -> tuple[MagicMock, MagicMock]:
    """Mock ``CDLL`` and ``find_library``; return the handle and the CDLL spy."""
    lib = MagicMock()
    cdll = MagicMock(return_value=lib)

    def find_library(_name: str) -> str | None:
        return found

    monkeypatch.setattr(ctypes, "CDLL", cdll)

    def find_spec(_name: str) -> None:
        return None

    monkeypatch.setattr(ctypes.util, "find_library", find_library)
    monkeypatch.setattr(importlib.util, "find_spec", find_spec)
    return lib, cdll


def test_open_uses_find_library_result(monkeypatch: pytest.MonkeyPatch) -> None:
    """The loader's own lookup wins: its soname is what CDLL is asked to open."""
    _, cdll = _mock_ctypes(monkeypatch, found="/opt/libglfw.dylib")

    GlfwLibrary()

    assert cdll.call_args.args[0] == "/opt/libglfw.dylib"


def test_open_prefers_the_copy_imgui_bundle_ships(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A system GLFW never stands in for the one that opened the window."""
    _, cdll = _mock_ctypes(monkeypatch, found="/opt/homebrew/lib/libglfw.dylib")
    spec = ModuleSpec("imgui_bundle", None, origin=str(tmp_path / "__init__.py"))

    def find_spec(_name: str) -> ModuleSpec:
        return spec

    def platform_library(_path: Path) -> bool:
        return True

    monkeypatch.setattr(importlib.util, "find_spec", find_spec)
    monkeypatch.setattr("pathlib.Path.exists", platform_library)
    monkeypatch.setattr("sys.platform", "darwin")

    GlfwLibrary()

    assert cdll.call_args.args[0] == str(tmp_path / "libglfw.3.dylib")


def test_open_falls_back_when_find_library_returns_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A ``None`` from find_library falls back to a platform soname, never raising.

    ``find_library`` returns ``None`` on stripped runtimes and nonstandard
    installs. The loader must still resolve a name and reach ``CDLL`` — the
    boundary the mock stands in for — rather than crashing on ``None``.
    """
    _, cdll = _mock_ctypes(monkeypatch, found=None)

    GlfwLibrary()

    cdll.assert_called_once()
    assert isinstance(cdll.call_args.args[0], str)
    assert cdll.call_args.args[0]  # a non-empty soname, not None


def test_set_window_attrib_calls_glfw(monkeypatch: pytest.MonkeyPatch) -> None:
    """set_window_attrib invokes glfwSetWindowAttrib with the passed value."""
    lib, _ = _mock_ctypes(monkeypatch, found="libglfw.so.3")

    GlfwLibrary().set_window_attrib(0x1234, 0x00020005, 1)

    lib.glfwSetWindowAttrib.assert_called_once()
    assert lib.glfwSetWindowAttrib.call_args.args[2] == 1


def test_set_window_opacity_calls_glfw(monkeypatch: pytest.MonkeyPatch) -> None:
    """set_window_opacity invokes glfwSetWindowOpacity with the requested opacity."""
    lib, _ = _mock_ctypes(monkeypatch, found="libglfw.so.3")

    GlfwLibrary().set_window_opacity(0x1234, 0.5)

    lib.glfwSetWindowOpacity.assert_called_once()
    assert lib.glfwSetWindowOpacity.call_args.args[1] == 0.5


def test_window_placement_reads_position_and_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The position and size come back from glfwGetWindowPos / glfwGetWindowSize."""
    lib, _ = _mock_ctypes(monkeypatch, found="libglfw.so.3")

    def fill(values: tuple[int, int]) -> object:
        def call(_window: object, first: object, second: object) -> None:
            # byref() results expose their target only through a private attribute.
            outs = (cast("Any", first)._obj, cast("Any", second)._obj)
            outs[0].value, outs[1].value = values

        return call

    lib.glfwGetWindowPos.side_effect = fill((40, 30))
    lib.glfwGetWindowSize.side_effect = fill((1300, 850))
    glfw = GlfwLibrary()

    assert glfw.window_position(0x1234) == (40, 30)
    assert glfw.window_size(0x1234) == (1300, 850)


def test_post_empty_event_wakes_the_event_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """The connection thread's wake reaches glfwPostEmptyEvent while GLFW is live."""
    lib, _ = _mock_ctypes(monkeypatch, found="libglfw.so.3")

    GlfwLibrary().post_empty_event()

    lib.glfwPostEmptyEvent.assert_called_once_with()
