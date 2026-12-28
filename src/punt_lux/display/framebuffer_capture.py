# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false, reportMissingModuleSource=false
"""FramebufferCapture -- the frame the display is about to present, as raw pixels."""

from __future__ import annotations

from typing import Self, final

import OpenGL.GL as GL
from imgui_bundle import imgui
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
