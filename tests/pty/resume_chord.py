"""Press the resume chord in a terminal that a fresh replica pool found running."""

from __future__ import annotations

from typing import TYPE_CHECKING, final
from unittest.mock import Mock

from imgui_bundle import imgui

from punt_lux.display.terminal.painter import Painter
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    import pytest

    from punt_lux.display.terminal.remote import RemoteSession

__all__ = ["ResumeChord"]


@final
class ResumeChord:
    """The user's Ctrl+Shift+Space, on real ImGui frames."""

    @staticmethod
    def press(monkeypatch: pytest.MonkeyPatch, session: RemoteSession) -> None:
        """Show ``session`` alone, click into it and press the chord."""
        with monkeypatch.context() as patch:
            patch.setattr(Painter, "paint", Mock())

            def shown(_name: str) -> RemoteSession:
                return session

            patch.setattr(RemoteSessions, "get", shown)
            display = RealImguiPopups(patch)
            try:
                spec = {"kind": "terminal", "id": "t", "session": "resumed"}
                display.show_wire("resumed", spec)
                display.frames(8)
                display.click_in("resumed", dx=60, dy=60)
                io = imgui.get_io()
                for down in (True, False):
                    io.add_key_event(imgui.Key.mod_ctrl, down)
                    io.add_key_event(imgui.Key.mod_shift, down)
                    io.add_key_event(imgui.Key.space, down)
                    display.frames(4)
            finally:
                display.destroy()
