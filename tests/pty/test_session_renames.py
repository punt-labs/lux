"""The daemon names each shell after its program, and tells watchers."""

from __future__ import annotations

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.core import SessionCore
from punt_lux.pty.environment import UserEnvironment
from punt_lux.pty.foreground_program import ForegroundProgram
from punt_lux.pty.launcher import Launcher
from punt_lux.pty.live_sessions import LiveSessions
from punt_lux.pty.session_roster import SessionRoster
from punt_lux.pty.theme_book import ThemeBook
from punt_lux.pty.viewers import ViewerBindings
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.session_events import SessionEvent
from tests.pty.fake_process import FakeFactory
from tests.pty.peer_link import PeerLink


class _Daemon:
    """A daemon over fake processes, with a clock the test moves."""

    def __init__(self) -> None:
        self.now = 0.0
        self.factory = FakeFactory()
        self.core = SessionCore(self.factory, clock=lambda: self.now)
        bindings = ViewerBindings()
        self.roster = SessionRoster(self.core, bindings, ThemeBook(self.core, bindings))
        self.watcher = PeerLink()
        self.roster.watch(self.watcher.peer)

    def shell(self, requested: str = "") -> str:
        return self.roster.create(
            NewRequest(len(self.factory.created) + 1, requested)
        ).name

    def run(self, program: str, index: int = 0) -> None:
        leader = ForegroundProgram(999 + index, program, False)
        self.factory.created[index].leader = leader

    def after(self, seconds: float) -> list[SessionEvent]:
        """Sweep now and ``seconds`` later; return the renames watchers heard."""
        self.now += LiveSessions.LOOK_S
        self.roster.sweep()
        # A watcher is sent more only once its last bytes have left.
        frames = self.watcher.received()
        self.now += seconds
        self.roster.sweep()
        heard = PeerLink.events(frames + self.watcher.received())
        return [e for e in heard if e.kind == "renamed"]


def test_a_program_names_its_terminal_and_watchers_are_told() -> None:
    daemon = _Daemon()
    name = daemon.shell()
    daemon.run("vim")
    assert daemon.after(2.0) == [SessionEvent("renamed", name, "vim")]
    assert daemon.core.describe()[0]["label"] == "vim"


def test_ls_changes_nothing() -> None:
    daemon = _Daemon()
    daemon.shell()
    daemon.run("ls")
    assert daemon.after(0.5) == []


def test_quitting_gives_the_terminal_number_back() -> None:
    daemon = _Daemon()
    name = daemon.shell()
    daemon.run("vim")
    daemon.after(2.0)
    daemon.factory.created[0].leader = ForegroundProgram(123, "bash", False)
    assert daemon.after(1.0) == [SessionEvent("renamed", name, "Terminal 1")]


def test_a_second_vim_is_numbered() -> None:
    daemon = _Daemon()
    daemon.shell()
    daemon.shell()
    daemon.run("vim", 0)
    daemon.run("vim", 1)
    daemon.after(2.0)
    assert [d["label"] for d in daemon.core.describe()] == ["vim", "vim (2)"]


def test_a_requested_name_is_kept() -> None:
    daemon = _Daemon()
    daemon.shell("work")
    daemon.run("vim")
    assert daemon.after(2.0) == []


def test_a_launcher_terminal_never_follows() -> None:
    _, naming = LiveSessions().spec(
        NewRequest(1, launcher="Monitor"), Launcher("Monitor", "htop")
    )
    assert (naming.label, naming.follows) == ("Monitor", False)


def test_a_new_shell_inherits_no_tmux_from_the_daemon(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TMUX", "/tmp/tmux-0/default,1,0")
    monkeypatch.setenv("TMUX_PANE", "%0")
    assert {"TMUX", "TMUX_PANE"}.isdisjoint(UserEnvironment.build())
