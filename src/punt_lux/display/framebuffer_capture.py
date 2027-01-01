# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false, reportMissingModuleSource=false
"""FramebufferCapture -- the frame the display is about to present, as raw pixels."""

from __future__ import annotations

import sys
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from typing import Self, final

import OpenGL.GL as GL
from imgui_bundle import imgui, implot
from OpenGL.error import GLError

from punt_lux.display.connection.raw_frame import RawFrame
from punt_lux.kernel.programmer_error import ProgrammerError

__all__ = ["FramebufferCapture", "ScreenReadError"]


class ScreenReadError(Exception):
    """The back buffer could not be read; the message never holds the pixels."""

    @classmethod
    def from_cause(cls, cause: Exception) -> Self:
        """Name the cause's type and GL code, never its text, which can hold pixels."""
        kind = type(cause).__name__
        if isinstance(cause, GLError):
            kind = f"{kind} {cause.err}"
        return cls(f"the screen could not be read ({kind})")


@final
class FramebufferCapture:
    """Read the drawn frame out of the back buffer.

    Runs on the render thread between ImGui's draw and the buffer swap, so
    ``GL_BACK`` holds the complete frame about to be presented. A read of
    ``GL_FRONT`` after the swap is blank on Mesa/GLX. The read is sized from
    the live framebuffer scale (``io.display_framebuffer_scale``, 2.0 on a
    Retina display); the ``final_app_window_screenshot_framebuffer_scale``
    global is 1.0 until ``run()`` exits and sizing from it reads one quarter of
    the buffer.
    """

    __slots__ = ()

    @staticmethod
    def offscreen(paint: Callable[[], None]) -> RawFrame:
        """Paint in a disposable context and read only its colour attachment."""
        try:
            with ExitStack() as cleanup:
                target = _Target.current()
                fbo = target.bind(cleanup)
                target.start(cleanup)
                paint()
                return target.finish(fbo)
        except Exception as exc:  # GL and extension errors may contain pixel data
            raise ScreenReadError.from_cause(exc) from exc

    @staticmethod
    def read_frame() -> RawFrame:
        """Read the whole back buffer at the live framebuffer scale, bottom row first.

        Raises:
            ScreenReadError: the read failed, whatever the GL binding raised.
        """
        try:
            return FramebufferCapture._read_back_buffer()
        except ProgrammerError:
            raise
        except Exception as exc:
            # Log the new message only: a traceback would print the cause's text.
            raise ScreenReadError.from_cause(exc) from exc

    @staticmethod
    def _read_back_buffer() -> RawFrame:
        io = imgui.get_io()
        scale_x, scale_y = (
            io.display_framebuffer_scale.x,
            io.display_framebuffer_scale.y,
        )
        fb_width = int(io.display_size.x * scale_x)
        fb_height = int(io.display_size.y * scale_y)
        GL.glReadBuffer(GL.GL_BACK)
        GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 1)
        data = GL.glReadPixels(
            0, 0, fb_width, fb_height, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE
        )
        return RawFrame(fb_width, fb_height, bytes(data))


@dataclass(frozen=True, slots=True)
class _Target:
    size: tuple[float, float]
    scale: tuple[float, float]

    @classmethod
    def current(cls) -> Self:
        if imgui.get_current_context() is None:
            raise RuntimeError("Display closed")
        io = imgui.get_io()
        size, scale = io.display_size, io.display_framebuffer_scale
        return cls((size.x, size.y), (scale.x, scale.y))

    @property
    def pixels(self) -> tuple[int, int]:
        return int(self.size[0] * self.scale[0]), int(self.size[1] * self.scale[1])

    def bind(self, cleanup: ExitStack) -> int:
        if min(self.pixels) <= 0:
            raise RuntimeError("empty framebuffer")
        for kind, binding in (
            (GL.GL_DRAW_FRAMEBUFFER, GL.GL_DRAW_FRAMEBUFFER_BINDING),
            (GL.GL_READ_FRAMEBUFFER, GL.GL_READ_FRAMEBUFFER_BINDING),
        ):
            cleanup.callback(GL.glBindFramebuffer, kind, GL.glGetIntegerv(binding))
        cleanup.callback(
            GL.glBindRenderbuffer,
            GL.GL_RENDERBUFFER,
            GL.glGetIntegerv(GL.GL_RENDERBUFFER_BINDING),
        )
        cleanup.callback(GL.glClearColor, *GL.glGetFloatv(GL.GL_COLOR_CLEAR_VALUE))
        cleanup.callback(GL.glColorMask, *GL.glGetBooleanv(GL.GL_COLOR_WRITEMASK))
        if GL.glIsEnabled(GL.GL_SCISSOR_TEST):
            cleanup.callback(GL.glEnable, GL.GL_SCISSOR_TEST)
            GL.glDisable(GL.GL_SCISSOR_TEST)
        GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)
        for param in (
            GL.GL_PACK_ALIGNMENT,
            GL.GL_PACK_ROW_LENGTH,
            GL.GL_PACK_SKIP_ROWS,
            GL.GL_PACK_SKIP_PIXELS,
            GL.GL_UNPACK_ALIGNMENT,
            GL.GL_UNPACK_ROW_LENGTH,
        ):
            cleanup.callback(GL.glPixelStorei, param, GL.glGetIntegerv(param))
            GL.glPixelStorei(
                param,
                1 if param in (GL.GL_PACK_ALIGNMENT, GL.GL_UNPACK_ALIGNMENT) else 0,
            )
        fbo = int(GL.glGenFramebuffers(1))
        if not fbo:
            raise RuntimeError("no framebuffer")
        cleanup.callback(GL.glDeleteFramebuffers, 1, [fbo])
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, fbo)
        color = int(GL.glGenRenderbuffers(1))
        cleanup.callback(GL.glDeleteRenderbuffers, 1, [color])
        GL.glBindRenderbuffer(GL.GL_RENDERBUFFER, color)
        GL.glRenderbufferStorage(GL.GL_RENDERBUFFER, GL.GL_RGBA8, *self.pixels)
        GL.glFramebufferRenderbuffer(
            GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, GL.GL_RENDERBUFFER, color
        )
        if GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) != GL.GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError("incomplete framebuffer")
        GL.glReadBuffer(GL.GL_COLOR_ATTACHMENT0)
        return fbo

    def start(self, cleanup: ExitStack) -> None:
        visible = imgui.get_current_context()
        if visible is None:
            raise RuntimeError("Display closed")
        cleanup.callback(imgui.set_current_context, visible)
        hidden = imgui.create_context(imgui.get_io().fonts)
        cleanup.callback(imgui.destroy_context, hidden)
        imgui.set_current_context(hidden)
        hidden.style = visible.style
        cleanup.callback(implot.set_current_context, implot.get_current_context())
        plot = implot.create_context()
        cleanup.callback(implot.destroy_context, plot)
        implot.set_current_context(plot)
        io = imgui.get_io()
        io.set_ini_filename("")
        io.display_size = imgui.ImVec2(*self.size)
        io.display_framebuffer_scale = imgui.ImVec2(*self.scale)
        io.delta_time = 1 / 60
        shader = "#version 150" if sys.platform == "darwin" else "#version 130"
        if not imgui.backends.opengl3_init(shader):
            raise RuntimeError("renderer unavailable")
        cleanup.callback(imgui.backends.opengl3_shutdown)
        imgui.backends.opengl3_new_frame()
        imgui.new_frame()

    @staticmethod
    def _require_target(fbo: int) -> None:
        if (
            int(GL.glGetIntegerv(GL.GL_READ_FRAMEBUFFER_BINDING)) != fbo
            or int(GL.glGetIntegerv(GL.GL_DRAW_FRAMEBUFFER_BINDING)) != fbo
            or int(GL.glGetIntegerv(GL.GL_READ_BUFFER)) != GL.GL_COLOR_ATTACHMENT0
        ):
            raise RuntimeError("lost Room framebuffer")

    def finish(self, fbo: int) -> RawFrame:
        imgui.render()
        self._require_target(fbo)
        GL.glClearColor(0.08, 0.10, 0.15, 1.0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        imgui.backends.opengl3_render_draw_data(imgui.get_draw_data())
        self._require_target(fbo)
        data = GL.glReadPixels(0, 0, *self.pixels, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE)
        return RawFrame(*self.pixels, bytes(data))
