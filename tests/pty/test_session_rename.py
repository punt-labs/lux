"""Typed names: what wins, what is refused, and what watchers hear."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.core import SessionCore
from punt_lux.pty.foreground_program import ForegroundProgram
from punt_lux.pty.launcher_catalogue import LauncherCatalogue
from punt_lux.pty.launcher_file import LauncherFile
from punt_lux.pty.peer_admission import PeerAdmission
from punt_lux.pty.session_refusal import (
    SessionNotFoundError,
    SessionRejectedError,
)
from punt_lux.pty.session_roster import SessionRoster
from punt_lux.pty.theme_book import ThemeBook
from punt_lux.pty.viewers import ViewerBindings
from punt_lux.terminal.hello_versions import HelloVersions
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.session_events import SessionEvent
from tests.pty.fake_process import FakeFactory
from tests.pty.peer_link import PeerLink


class _Daemon:
    """A daemon over fake processes, with a clock the test moves."""

    def __init__(self, catalogue: LauncherCatalogue | None = None) -> None:
        self.now = 0.0
        self.factory = FakeFactory()
        self.core = SessionCore(
            self.factory, clock=lambda: self.now, catalogue=catalogue
        )
        bindings = ViewerBindings()
        self.roster = SessionRoster(self.core, bindings, ThemeBook(self.core, bindings))
        self.watcher = PeerLink()
        self.roster.watch(self.watcher.peer)

    def shell(self) -> str:
        return self.roster.create(NewRequest(len(self.factory.created) + 1)).name

    def run(self, program: str, index: int = 0) -> None:
        leader = ForegroundProgram(999 + index, program, False)
        self.factory.created[index].leader = leader
        self.later()
        self.later()

    def later(self) -> None:
        self.now += 2.0
        self.roster.sweep()

    def heard(self) -> list[SessionEvent]:
        """Every rename the watcher has been sent since last asked."""
        self.roster.sweep()
        frames = self.watcher.received()
        self.roster.sweep()
        events = PeerLink.events(frames + self.watcher.received())
        return [e for e in events if e.kind == "renamed"]

    def labels(self) -> list[object]:
        return [d["label"] for d in self.core.describe()]


def test_a_typed_name_is_told_to_watchers() -> None:
    daemon = _Daemon()
    name = daemon.shell()
    assert daemon.roster.rename(name, "deploys") == "deploys"
    assert daemon.heard() == [SessionEvent("renamed", name, "deploys")]


def test_a_typed_name_beats_the_program() -> None:
    daemon = _Daemon()
    name = daemon.shell()
    daemon.roster.rename(name, "mine")
    daemon.run("vim")
    assert daemon.labels() == ["mine"]


def test_a_follower_makes_way_for_a_typed_name() -> None:
    daemon = _Daemon()
    follower = daemon.shell()
    other = daemon.shell()
    daemon.run("vim", 0)
    daemon.heard()
    daemon.roster.rename(other, "vim")
    assert daemon.labels() == ["vim (2)", "vim"]
    assert daemon.heard() == [
        SessionEvent("renamed", follower, "vim (2)"),
        SessionEvent("renamed", other, "vim"),
    ]


@pytest.mark.parametrize("blank", ["", "  "])
def test_clearing_a_name_never_typed_changes_and_announces_nothing(
    blank: str,
) -> None:
    daemon = _Daemon()
    _, middle, last = daemon.shell(), daemon.shell(), daemon.shell()
    for index in range(3):
        daemon.run("vim", index)
    daemon.roster.kill(middle)
    daemon.heard()
    assert daemon.roster.rename(last, blank) == "vim (3)"
    assert daemon.labels() == ["vim", "vim (3)"]
    assert daemon.heard() == []


def test_a_launcher_sessions_name_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "terminals.toml"
    path.write_text('[[launcher]]\nname = "Tool"\ncommand = "tool"\n')
    daemon = _Daemon(LauncherCatalogue(LauncherFile(path)))
    daemon.roster.create(NewRequest(1, launcher="Tool"))
    shell = daemon.roster.create(NewRequest(2)).name
    with pytest.raises(SessionRejectedError, match=r"^already in use$"):
        daemon.roster.rename(shell, "Tool")
    assert daemon.labels() == ["Tool", "Terminal 1"]


def test_clearing_a_launcher_terminals_name_gives_the_launchers_back(
    tmp_path: Path,
) -> None:
    path = tmp_path / "terminals.toml"
    path.write_text('[[launcher]]\nname = "Tool"\ncommand = "tool"\n')
    daemon = _Daemon(LauncherCatalogue(LauncherFile(path)))
    session = daemon.roster.create(NewRequest(1, launcher="Tool")).name
    assert daemon.roster.rename(session, "Deploys") == "Deploys"
    daemon.run("vim", 0)
    assert daemon.labels() == ["Deploys"]
    assert daemon.roster.rename(session, "") == "Tool"
    assert daemon.labels() == ["Tool"]


def test_a_retried_new_with_a_cleaned_label_returns_the_first_terminal() -> None:
    daemon = _Daemon()
    request = NewRequest(1, "okinos :: lux", token="a")
    first = daemon.roster.launch(request)
    again = daemon.roster.launch(request)
    assert again["session"] == first["session"]
    assert again["label"] == "okinos: lux"
    assert len(daemon.factory.created) == 1


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_blank_name_follows_the_program_again_at_once(blank: str) -> None:
    daemon = _Daemon()
    name = daemon.shell()
    daemon.roster.rename(name, "mine")
    daemon.run("vim")
    assert daemon.roster.rename(name, blank) == "vim"


def test_a_cleared_name_does_not_return_to_a_program_that_left() -> None:
    daemon = _Daemon()
    name = daemon.shell()
    daemon.run("vim")
    daemon.roster.rename(name, "mine")
    daemon.factory.created[0].leader = ForegroundProgram(123, "bash", False)
    daemon.later()
    daemon.later()
    assert daemon.roster.rename(name, "") == "Terminal 1"


@pytest.mark.parametrize("taken", ["work", "Terminal 2", "Terminal 1"])
def test_another_sessions_reserved_name_is_refused(taken: str) -> None:
    daemon = _Daemon()
    first, _, third = daemon.shell(), daemon.shell(), daemon.shell()
    daemon.roster.rename(first, "work")
    with pytest.raises(SessionRejectedError, match=r"^already in use$"):
        daemon.roster.rename(third, taken)
    assert daemon.labels() == ["work", "Terminal 2", "Terminal 3"]


def test_a_session_may_type_its_own_name() -> None:
    daemon = _Daemon()
    name = daemon.shell()
    assert daemon.roster.rename(name, "Terminal 1") == "Terminal 1"


@pytest.mark.parametrize(
    ("typed", "label"),
    [
        ("okinos :: lux :: root", "okinos: lux: root"),
        ("a:\u200d:b", "a: b"),
        ("a:\ufe0f:b", "a: b"),
        ("a\x1b\u202e\x00b", "ab"),
        ("  two\n\twords  ", "two words"),
    ],
)
def test_a_typed_name_cannot_pose_as_a_frame_address(typed: str, label: str) -> None:
    daemon = _Daemon()
    assert daemon.roster.rename(daemon.shell(), typed) == label


@pytest.mark.parametrize(
    ("typed", "reason"),
    [("x" * 65, "longer than 64"), ("\u200b\u2800", "nothing that can be seen")],
)
def test_an_unusable_name_is_refused_and_changes_nothing(
    typed: str, reason: str
) -> None:
    daemon = _Daemon()
    name = daemon.shell()
    with pytest.raises(SessionRejectedError, match=reason):
        daemon.roster.rename(name, typed)
    assert daemon.labels() == ["Terminal 1"]


def test_a_name_at_the_limit_is_taken() -> None:
    daemon = _Daemon()
    assert daemon.roster.rename(daemon.shell(), "x" * 64) == "x" * 64


@pytest.mark.parametrize(
    ("asked", "label"),
    [
        ("okinos :: lux :: root", "okinos: lux: root"),
        ("a:\ufe0f:b", "a: b"),
    ],
)
def test_a_new_terminals_label_cannot_pose_as_a_frame_address(
    asked: str, label: str
) -> None:
    daemon = _Daemon()
    daemon.roster.create(NewRequest(1, asked))
    assert daemon.labels() == [label]


def test_a_session_that_never_existed_is_refused() -> None:
    with pytest.raises(SessionNotFoundError, match="has closed"):
        _Daemon().roster.rename("t0.9", "work")


def test_a_session_whose_program_ended_is_refused() -> None:
    daemon = _Daemon()
    name = daemon.shell()
    daemon.factory.created[0].exit()
    daemon.core.pump()
    with pytest.raises(SessionNotFoundError, match="has closed"):
        daemon.roster.rename(name, "work")


def test_a_rename_racing_the_exit_is_followed_only_by_the_end() -> None:
    daemon = _Daemon()
    name = daemon.shell()
    daemon.factory.created[0].exit()  # not pumped: the daemon still sees it run
    assert daemon.roster.rename(name, "late") == "late"
    daemon.core.pump()
    daemon.roster.sweep()
    frames = daemon.watcher.received()
    daemon.later()
    daemon.later()
    events = PeerLink.events(frames + daemon.watcher.received())
    assert [e for e in events if e.kind != "created"] == [
        SessionEvent("renamed", name, "late"),
        SessionEvent("ended", name, "late"),
    ]


@pytest.mark.parametrize(
    ("daemon_wire", "client_wire", "fix"),
    [
        (10, 9, "lux display restart"),
        (9, 10, "lux terminal restart"),
    ],
)
def test_a_version_9_peer_is_refused_with_the_fix(
    daemon_wire: int, client_wire: int, fix: str
) -> None:
    mine = HelloVersions.current()
    admission = PeerAdmission(HelloVersions(daemon_wire, mine.snapshot))
    link = PeerLink()
    hello = HelloVersions(client_wire, mine.snapshot).hello(1)
    with pytest.raises(SessionRejectedError, match=fix):
        admission.admit(link.peer, hello)
    link.close()
