"""A link lookup reads only cells the terminal holds, whatever a program wrote."""

from __future__ import annotations

from typing import Final

import numpy as np
import pytest
from imgui_bundle import imgui

from punt_lux.display.terminal.screen_link import ScreenLink
from punt_lux.display.terminal.view import TerminalView
from tests.display.terminal.imgui_screen import Screen, screen

__all__ = ["screen"]

_PIECES: Final = (
    "https://x.dev/a ",
    "s" * 17,
    "-" * 9,
    "漢字",
    "a漢" * 7,
    "\r\n",
    "\x1b]8;;https://y.dev\x1b\\tag\x1b]8;;\x1b\\",
    "\x1b[?1049h",
    "\x1b[?1049l",
    "\x1b[2J",
    "\x1b[3J",
    "\x1bM",
    "\x1b[2L",
    "\x1b[2M",
    "\x1b[3P",
    "\x1b[3@",
    "\x1b[?7l",
    "\x1b[?7h",
    "\x1b[?40h\x1b[?3l",
)


def test_a_wrapped_last_row_is_looked_up_in_range(screen: Screen) -> None:
    cols, rows = screen.view.cols, screen.view.rows
    # A status line under a scroll region, written one line too long, leaves
    # the screen's last row flagged as running on into a row it does not have.
    status = f"\x1b[2J\x1b[1;{rows - 2}r\x1b[{rows};1H" + "s" * (cols + 5)
    screen.view.feed(status.encode())
    screen.frame()
    screen.point(cols - 3, rows - 1)
    screen.key(imgui.Key.mod_ctrl, down=True)
    assert screen.view.links.underlined(screen.view.term) == ()


def test_a_cell_the_program_shrank_away_holds_no_link(screen: Screen) -> None:
    screen.view.feed(b"\x1b[?40h\x1b[?3l")  # 80 columns, the view unaware
    screen.frame()
    screen.point(screen.view.cols - 3)
    screen.key(imgui.Key.mod_ctrl, down=True)
    assert screen.view.links.underlined(screen.view.term) == ()


def _write(random: np.random.Generator, view: TerminalView) -> None:
    cols, rows = view.cols, view.rows
    match int(random.integers(6)):
        case 0:
            width, height = random.integers((2, 2), (16, 8))
            view.resize_from_daemon(int(width), int(height))
        case 1:
            top, bottom = sorted(random.choice(rows, 2, replace=False) + 1)
            view.feed(f"\x1b[{top};{bottom}r".encode())
        case 2:
            row, col = random.integers(1, (rows + 1, cols + 1))
            view.feed(f"\x1b[{row};{col}H".encode())
        case 3:  # a status line under a scroll region, one cell too long
            status = f"\x1b[1;{rows - 1}r\x1b[{rows};1H" + "s" * (cols + 1)
            view.feed(status.encode())
        case _:
            picked = random.integers(len(_PIECES), size=3)
            view.feed("".join(_PIECES[i] for i in picked).encode())


@pytest.mark.parametrize("seed", range(8))
def test_every_cell_of_a_scrambled_screen_is_looked_up(seed: int) -> None:
    random = np.random.default_rng(seed)
    view = TerminalView(12, 5, scrollback=20)
    for _ in range(40):
        _write(random, view)
        cols = view.term.size[0]
        for row in range(view.term.get("total_rows", "size_t")):
            for col in range(cols):
                ScreenLink.at(view.term, (col, row))
    view.close()
