"""The diagnostic accepts the whole highlighted target, including padding."""

from __future__ import annotations

import os
import re
from unittest.mock import patch

import pytest

from tests.pty import mouse_probe


@pytest.mark.parametrize(
    ("cols", "column", "cell"), [(80, 33, 33), (80, 48, 47), (12, 6, 6)]
)
def test_probe_accepts_painted_edges(
    cols: int, column: int, cell: int, capsys: pytest.CaptureFixture[str]
) -> None:
    pixel = f"\x1b[<0;{(column - 1) * 8 + 1};337m".encode()
    events = [pixel, f"\x1b[<0;{cell};22m".encode(), b"q"]
    with (
        patch("os.get_terminal_size", return_value=os.terminal_size((cols, 24))),
        patch("select.select", return_value=([1], [], [])),
        patch("sys.stdin"),
        patch("os.read", side_effect=events),
        patch("termios.tcgetattr"),
        patch("termios.tcsetattr"),
        patch("tty.setcbreak"),
    ):
        mouse_probe.main()
    output = capsys.readouterr().out
    targets = re.findall(r"\x1b\[7m([^\x1b]+)\x1b\[0m", output)
    assert targets and all(len(label) <= cols for label in targets)
    assert f"PASS pixels: row 22, column {column}" in output
    assert f"PASS cells: row 22, column {cell}" in output
