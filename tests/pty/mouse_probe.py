"""Show the row hit by SGR pixel and cell clicks in a private demo terminal.

Run with the standard library alone. Click the highlighted last-but-two row
once per mode. The program reads only its own terminal and writes no files.
"""

from __future__ import annotations

import os
import re
import select
import sys
import termios
import tty

_CSI = "\x1b["
_RELEASE = re.compile(rb"\x1b\[<0;(\d+);(\d+)m")


def _draw(cols: int, rows: int, mode: str, result: str) -> range:
    target = f"  CLICK {mode}  "
    if len(target) > cols:
        target = mode[:cols]
    column = (cols - len(target)) // 2 + 1
    sys.stdout.write(
        f"{_CSI}2J{_CSI}2;3HTerminal pointer check     {cols} x {rows}"
        f"{_CSI}4;3H{result}"
        f"{_CSI}{rows - 2};{column}H{_CSI}7m{target}{_CSI}0m"
        f"{_CSI}{rows};3Hq: quit"
    )
    sys.stdout.flush()
    return range(column, column + len(target))


def _check() -> None:
    pixels = True
    result = "Click the highlighted label near the bottom."
    pending = b""
    size = os.get_terminal_size()
    while True:
        cols, rows = size
        target = _draw(cols, rows, "PIXELS" if pixels else "CELLS", result)
        while not select.select([sys.stdin], [], [], 0.2)[0]:
            if size != os.get_terminal_size():
                size = os.get_terminal_size()
                break
        else:
            data = os.read(sys.stdin.fileno(), 1024)
            if not data or b"q" in data:
                return
            pending = (pending + data)[-1024:]
            if not (release := _RELEASE.search(pending)):
                continue
            x, y = map(int, release.groups())
            pending = b""
            if pixels:
                # The authority's in-band resize report uses 8 by 16 pixels.
                x, y = (x - 1) // 8 + 1, (y - 1) // 16 + 1
            hit = y == rows - 2 and x in target
            verdict = "PASS" if hit else "MISS"
            mode = "pixels" if pixels else "cells"
            result = f"{verdict} {mode}: row {y}, column {x}; expected row {rows - 2}"
            if hit and pixels:
                pixels = False
                sys.stdout.write(f"{_CSI}?1016l{_CSI}?1006h")


def main() -> None:
    """Enable tracking for this probe only and always restore the terminal."""
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        sys.stdout.write(f"{_CSI}?1049h{_CSI}?25l{_CSI}?1000h{_CSI}?1006h{_CSI}?1016h")
        _check()
    finally:
        sys.stdout.write(f"{_CSI}?1016l{_CSI}?1006l{_CSI}?1000l{_CSI}?25h{_CSI}?1049l")
        sys.stdout.flush()
        termios.tcsetattr(fd, termios.TCSANOW, saved)


if __name__ == "__main__":
    main()
