"""A new terminal font resizes the program in a running terminal and keeps it."""

from __future__ import annotations

import re
import shlex
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")
pytest.importorskip("imgui_bundle")

from imgui_bundle import imgui

from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.terminal_text import TerminalText
from tests.display.terminal.live_font import kept_font, text
from tests.pty.launchers import Launch
from tests.pty.terminal_rig import TerminalRig
from tests.pty.test_remote_live import PoolWait

__all__ = ["kept_font", "text"]

pytestmark = pytest.mark.integration

# Says its size at the start and at every SIGWINCH, and echoes a line.
_PROGRAM = """
import os, signal, sys
def say(*_):
    size = os.get_terminal_size()
    print(f"[{size.columns}x{size.lines}]", flush=True)
signal.signal(signal.SIGWINCH, say)
say()
for line in sys.stdin:
    print("ECHO:" + line.strip(), flush=True)
"""


class _Window:
    """One terminal in a frame of a fixed size, painted while it is waited for."""

    def __init__(self, rig: TerminalRig, name: str, text: TerminalText) -> None:
        self._rig, self._text = rig, text
        self.session: RemoteSession = rig.get(name)

    def until(self, condition: Callable[[], bool]) -> None:
        def painted() -> bool:
            self._paint()
            return condition()

        PoolWait.until(self._rig, painted)

    def said(self) -> tuple[int, int]:
        """Return the size the program last said it has."""
        sizes = re.findall(r"\[(\d+)x(\d+)\]", self.session.view.term.text())
        return (int(sizes[-1][0]), int(sizes[-1][1])) if sizes else (0, 0)

    def agrees(self) -> bool:
        return self.said() == self.session.view.size

    def _paint(self) -> None:
        self._text.follow()
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(900, 600))
        imgui.begin("terminal")
        with TerminalFont.worn():
            self.session.view.render_in_child("shell")
        imgui.end()
        imgui.render()


def test_the_program_is_told_its_new_size_and_keeps_running(
    daemon: Path, launch: Launch, text: TerminalText
) -> None:
    name = launch.session(shlex.join([sys.executable, "-u", "-c", _PROGRAM]))
    text.load()
    rig = TerminalRig(daemon)
    try:
        window = _Window(rig, name, text)
        window.until(window.agrees)
        first, pid = window.said(), PoolWait.pid(daemon)

        for _step in range(9):
            text.grow()
        window.until(lambda: window.agrees() and window.said() != first)
        larger = window.said()
        text.choose_face("inconsolata")
        window.until(lambda: window.agrees() and window.said() != larger)

        assert larger[0] < first[0]
        assert larger[1] < first[1]
        assert PoolWait.pid(daemon) == pid
        window.session.write(b"hello\n")
        window.until(lambda: "ECHO:hello" in window.session.view.term.text())
    finally:
        rig.close()
