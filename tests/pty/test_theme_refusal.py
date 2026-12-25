"""A terminal library that refuses a colour keeps the session and is retried."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import TYPE_CHECKING

import pytest

pytest.importorskip("pyghostty")

from punt_lux.terminal import colours, ffi
from tests.pty.theme_rig import BLACK, LIGHT_NOTICE, TELL_ME, WHITE, ThemeRig

if TYPE_CHECKING:
    from pyghostty._ffi import CData, GhosttyTerminalImpl, Pointer


class RefusingLib:
    """The native library, refusing its next ``refusals`` terminal settings."""

    refusals: int

    def __init__(self) -> None:
        self.refusals = 0
        self._real = ffi.lib

    def ghostty_terminal_set(
        self, term: Pointer[GhosttyTerminalImpl], option: int, value: CData
    ) -> int:
        if self.refusals:
            self.refusals -= 1
            return 1
        return self._real.ghostty_terminal_set(term, option, value)

    def __getattr__(self, name: str) -> object:
        return getattr(self._real, name)


@pytest.fixture
def rig() -> Iterator[ThemeRig]:
    built = ThemeRig()
    yield built
    built.close()


def test_a_refused_colour_is_logged_and_tried_again(
    rig: ThemeRig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    refused, sound = rig.program(TELL_ME), rig.program(TELL_ME)
    native = RefusingLib()
    monkeypatch.setattr(colours, "lib", native)
    display = rig.display()

    native.refusals = 1
    rig.declare(display, "light")

    assert (refused.written, sound.written) == ([], [LIGHT_NOTICE])
    assert rig.asked_background(refused) == BLACK
    assert any(r.levelno == logging.WARNING for r in caplog.records)

    refused.written.clear()
    rig.declare(display, "light")

    assert refused.written == [LIGHT_NOTICE]
    assert rig.asked_background(refused) == WHITE
