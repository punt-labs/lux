"""A real tmux, on a real pty, copies to the Display's clipboard."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from imgui_bundle import imgui

from punt_lux.display.terminal.view import TerminalView
from punt_lux.pty.holder import PtyHolder

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is not installed"),
]


@pytest.fixture
def clipboard(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    copied: list[str] = []
    monkeypatch.setattr(imgui, "set_clipboard_text", copied.append)
    return copied


@pytest.fixture
def root() -> Iterator[Path]:
    """A private directory holding the only tmux server this test talks to."""
    path = Path(tempfile.mkdtemp(prefix="lxcb-", dir="/tmp"))
    yield path
    subprocess.run(
        ["/usr/bin/env", "tmux", "-S", str(path / "s"), "kill-server"],
        check=False,
        capture_output=True,
    )
    shutil.rmtree(path, ignore_errors=True)


def test_a_tmux_copy_reaches_the_clipboard(clipboard: list[str], root: Path) -> None:
    config = root / "tmux.conf"
    config.write_text("set -g set-clipboard on\n")
    # -w is what copy mode does: fill the buffer and tell the outer terminal.
    pane = f"sleep 1; printf from-tmux | tmux -S {root}/s load-buffer -w -; sleep 30"
    holder = PtyHolder(
        ["tmux", "-S", str(root / "s"), "-f", str(config), "new-session", pane],
        environment={"TERM": "xterm-256color", "TMUX": ""},
    )
    view = TerminalView()
    try:
        view.on_input = holder.write  # tmux asks what terminal it is on
        deadline = time.monotonic() + 10
        while not clipboard and time.monotonic() < deadline:
            view.feed(holder.pump())
            time.sleep(0.01)
    finally:
        view.close()
        holder.close()
        while not holder.reap():
            time.sleep(0.01)
    assert clipboard == ["from-tmux"]
