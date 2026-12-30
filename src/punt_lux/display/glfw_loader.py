"""The process's live libglfw handle, resolved and reached across platforms."""

from __future__ import annotations

import ctypes
import ctypes.util
import importlib.util
import sys
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable


@final
class GlfwLibrary:
    """The already-loaded libglfw handle, opened once without reloading it.

    ``RTLD_NOLOAD`` returns the existing handle instead of mapping a second
    copy — a duplicate map triggers Objective-C class warnings on macOS — and
    is POSIX-only, so ``getattr`` falls back to ``0`` where the constant is
    absent. The copy imgui_bundle ships is the one that opens the window, so it
    is named by path; only without it is the soname resolved through
    ``ctypes.util.find_library``, with a per-platform fallback. The class owns
    both resolution and the thin ``glfwSetWindow*`` calls so the window wrapper
    never imports ctypes resolution details.
    """

    __slots__ = ("_lib",)

    _lib: ctypes.CDLL

    _KEY_CALLBACK: ClassVar = ctypes.CFUNCTYPE(
        None,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
    )

    _FALLBACK_SONAMES: ClassVar[dict[str, str]] = {"darwin": "libglfw.3.dylib"}
    _DEFAULT_SONAME: ClassVar[str] = "libglfw.so.3"

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._lib = ctypes.CDLL(cls._soname(), mode=getattr(ctypes, "RTLD_NOLOAD", 0))
        return self

    def post_empty_event(self) -> None:
        """Wake the thread blocked in GLFW's event wait; safe from any thread."""
        self._lib.glfwPostEmptyEvent()

    def window_attrib(self, address: int, attrib: int) -> int:
        """Return integer window ``attrib`` of the window at ``address``."""
        self._lib.glfwGetWindowAttrib.argtypes = [ctypes.c_void_p, ctypes.c_int]
        return int(self._lib.glfwGetWindowAttrib(ctypes.c_void_p(address), attrib))

    def current_context(self) -> int:
        """Return the window whose context this thread draws into, 0 for none.

        Only the copy of GLFW that opened the window can name it.
        """
        self._lib.glfwGetCurrentContext.restype = ctypes.c_void_p
        return self._lib.glfwGetCurrentContext() or 0

    def set_window_attrib(self, address: int, attrib: int, value: int) -> None:
        """Set integer window ``attrib`` to ``value`` on the window at ``address``."""
        self._lib.glfwSetWindowAttrib.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
        ]
        self._lib.glfwSetWindowAttrib(ctypes.c_void_p(address), attrib, value)

    def observe_keys(self, address: int, observe: Callable[[int, int], None]) -> object:
        """Show ``observe`` each key and action before the callback already set.

        Return the new callback, which the caller keeps alive as long as the
        window: GLFW holds only its address.
        """
        previous: list[Callable[..., None]] = []

        def on_key(
            window: int, key: int, scancode: int, action: int, mods: int
        ) -> None:
            observe(key, action)
            for chained in previous:
                chained(window, key, scancode, action, mods)

        callback = self._KEY_CALLBACK(on_key)
        setter = self._lib.glfwSetKeyCallback
        setter.argtypes = [ctypes.c_void_p, self._KEY_CALLBACK]
        setter.restype = ctypes.c_void_p
        if address_before := setter(ctypes.c_void_p(address), callback):
            previous.append(self._KEY_CALLBACK(address_before))
        return callback

    def set_window_opacity(self, address: int, opacity: float) -> None:
        """Set the opacity of the window at ``address`` (0.0 .. 1.0)."""
        self._lib.glfwSetWindowOpacity.argtypes = [ctypes.c_void_p, ctypes.c_float]
        self._lib.glfwSetWindowOpacity(ctypes.c_void_p(address), opacity)

    def window_position(self, address: int) -> tuple[int, int]:
        """Return the screen position of the window at ``address``."""
        x, y = ctypes.c_int(), ctypes.c_int()
        self._lib.glfwGetWindowPos.argtypes = [ctypes.c_void_p] + [
            ctypes.POINTER(ctypes.c_int)
        ] * 2
        self._lib.glfwGetWindowPos(
            ctypes.c_void_p(address), ctypes.byref(x), ctypes.byref(y)
        )
        return (x.value, y.value)

    def window_size(self, address: int) -> tuple[int, int]:
        """Return the size in screen units of the window at ``address``."""
        width, height = ctypes.c_int(), ctypes.c_int()
        self._lib.glfwGetWindowSize.argtypes = [ctypes.c_void_p] + [
            ctypes.POINTER(ctypes.c_int)
        ] * 2
        self._lib.glfwGetWindowSize(
            ctypes.c_void_p(address), ctypes.byref(width), ctypes.byref(height)
        )
        return (width.value, height.value)

    def primary_work_area(self) -> tuple[int, int, int, int]:
        """Return the primary monitor's usable ``(x, y, width, height)``.

        Raises:
            OSError: GLFW cannot start or reports no monitor.
        """
        self._start()
        self._lib.glfwGetPrimaryMonitor.restype = ctypes.c_void_p
        monitor = self._lib.glfwGetPrimaryMonitor()
        if not monitor:
            raise OSError("glfw reports no primary monitor")
        return self._work_area(monitor)

    def work_areas(self) -> tuple[tuple[int, int, int, int], ...]:
        """Return every monitor's usable ``(x, y, width, height)``.

        Raises:
            OSError: GLFW cannot start.
        """
        self._start()
        count = ctypes.c_int()
        self._lib.glfwGetMonitors.restype = ctypes.POINTER(ctypes.c_void_p)
        monitors = self._lib.glfwGetMonitors(ctypes.byref(count))
        return tuple(self._work_area(monitors[i]) for i in range(count.value))

    def _start(self) -> None:
        """Initialise GLFW.

        ``glfwInit`` is idempotent and ``glfwTerminate`` is never called: while
        the window is open it would destroy it.
        """
        if not self._lib.glfwInit():
            raise OSError("glfwInit failed")

    def _work_area(self, monitor: int) -> tuple[int, int, int, int]:
        x, y, width, height = (ctypes.c_int() for _ in range(4))
        self._lib.glfwGetMonitorWorkarea.argtypes = [ctypes.c_void_p] + [
            ctypes.POINTER(ctypes.c_int)
        ] * 4
        self._lib.glfwGetMonitorWorkarea(
            ctypes.c_void_p(monitor),
            ctypes.byref(x),
            ctypes.byref(y),
            ctypes.byref(width),
            ctypes.byref(height),
        )
        return (x.value, y.value, width.value, height.value)

    @classmethod
    def _soname(cls) -> str:
        """Return libglfw's path or name, preferring imgui_bundle's own copy."""
        soname = cls._FALLBACK_SONAMES.get(sys.platform, cls._DEFAULT_SONAME)
        bundle = importlib.util.find_spec("imgui_bundle")
        if bundle and bundle.origin:
            bundled = Path(bundle.origin).with_name(soname)
            if bundled.exists():
                return str(bundled)
        return ctypes.util.find_library("glfw") or soname
