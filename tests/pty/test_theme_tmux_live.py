"""A theme change reaches an attached tmux, and nothing else."""

from __future__ import annotations

import shutil
from collections.abc import Iterator

import pytest

pytest.importorskip("pyghostty")

from tests.pty.tmux_rig import TmuxRig

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is not installed"),
]

LIGHT = b"\x1b]10;rgb:1111/1111/1111\x07\x1b]11;rgb:ffff/ffff/ffff\x07"
DARK = b"\x1b]10;rgb:ecec/ecec/ecec\x07\x1b]11;rgb:1616/1616/1616\x07"
LIGHT_NOTICE = b"\x1b[?997;2n"
DARK_NOTICE = b"\x1b[?997;1n"

NO_ALTERNATE_SCREEN = "set -as terminal-overrides ',*:smcup@:rmcup@'"


@pytest.fixture(params=["", NO_ALTERNATE_SCREEN], ids=["default", "no-smcup"])
def rig(request: pytest.FixtureRequest) -> Iterator[TmuxRig]:
    built = TmuxRig(str(request.param))
    yield built
    built.close()


def _attached(rig: TmuxRig) -> None:
    rig.tmux("new-session -s s")
    rig.wait(lambda: rig.tmux_running(raw=True), "tmux to attach")
    rig.settle(1.0)


def _owed(rig: TmuxRig, notice: bytes, colours: bytes) -> bytes:
    """Return what tmux is owed: tmux 3.4 sets no mode 2031, newer ones do."""
    return notice + colours if rig.wants_notices() else colours


def test_a_change_reaches_an_attached_tmux_and_its_panes(rig: TmuxRig) -> None:
    _attached(rig)
    owed = _owed(rig, LIGHT_NOTICE, LIGHT)
    assert rig.wrote("light") == owed
    assert b"rgb:ffff/ffff/ffff" in rig.pane_background()


def test_nothing_is_written_while_tmux_is_suspended_or_detached(
    rig: TmuxRig,
) -> None:
    _attached(rig)
    rig.type("\x02\x1a")
    rig.wait(rig.shell_running, "tmux to suspend")
    assert rig.wrote("light") == b""
    rig.command("fg")
    rig.wait(lambda: rig.tmux_running(raw=True), "tmux to resume")
    rig.settle(1.0)
    owed = _owed(rig, DARK_NOTICE, DARK)
    assert rig.wrote("dark") == owed
    rig.type("\x02d")
    rig.wait(rig.shell_running, "tmux to detach")
    assert rig.wrote("light") == b""


def test_a_tmux_command_that_only_waits_is_not_written_to(rig: TmuxRig) -> None:
    rig.detached_session()
    rig.tmux("wait-for done")
    rig.wait(rig.tmux_running, "wait-for to start")
    assert rig.wrote("light") == b""
    assert rig.tmux_running(), "wait-for left the foreground"


def test_a_raw_program_named_tmux_that_never_asked_is_not_written_to(
    rig: TmuxRig,
) -> None:
    rig.impostor()
    rig.wait(rig.impostor_running, "the impostor to start")
    assert rig.wrote("light") == b""
    assert rig.impostor_running(), "the impostor left the foreground"
