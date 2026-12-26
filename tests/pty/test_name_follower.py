"""Who leads a shell's terminal, and how soon the name follows."""

from __future__ import annotations

from typing import Self

from punt_lux.pty.foreground_program import ForegroundProgram
from punt_lux.pty.local_host import LocalHost
from punt_lux.pty.name_follower import NameFollower
from punt_lux.pty.program_title import ProgramTitle

_SHELL_PID = 10


class Clock:
    """Time that moves only when a test moves it."""

    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class Terminal:
    """A follower, its clock and whoever leads."""

    clock: Clock
    follower: NameFollower
    leader: ForegroundProgram

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.clock = Clock()
        self.follower = NameFollower(self.clock, _SHELL_PID, LocalHost("pembroke"))
        self.prompt()
        return self

    def prompt(self) -> None:
        self.run("bash", pid=_SHELL_PID)

    def run(self, name: str, pid: int = 20) -> None:
        self.leader = ForegroundProgram(pid, name, is_raw=False)
        self.follower.observe(self.leader)

    def title(self, text: str) -> None:
        self.follower.titled(self.leader, ProgramTitle(text))

    def after(self, seconds: float) -> str:
        self.clock.now += seconds
        self.follower.observe(self.leader)
        return self.follower.current()


def test_a_program_names_the_terminal_after_it_has_led_for_a_while() -> None:
    term = Terminal()
    term.run("vim")
    assert term.after(1.4) == ""
    assert term.after(0.1) == "vim"


def test_a_quick_command_changes_nothing() -> None:
    term = Terminal()
    term.run("ls")
    assert term.after(1.0) == ""
    term.prompt()
    assert term.after(5.0) == ""


def test_the_name_goes_back_half_a_second_after_the_shell_returns() -> None:
    term = Terminal()
    term.run("vim")
    term.after(2.0)
    term.prompt()
    assert term.after(0.4) == "vim"
    assert term.after(0.1) == ""


def test_a_title_set_by_the_program_wins_over_its_command() -> None:
    term = Terminal()
    term.run("vim")
    term.title("notes.md")
    assert term.after(1.5) == "notes.md"


def test_the_prompts_title_is_ignored() -> None:
    term = Terminal()
    term.title("jim@pembroke: ~/src")
    term.run("vim")
    assert term.after(1.5) == "vim"


def test_a_repeated_title_counts_for_the_second_run() -> None:
    term = Terminal()
    for pid in (20, 21):
        term.run("vim", pid=pid)
        term.title("notes.md")
        assert term.after(1.5) == "notes.md"
        term.prompt()
        assert term.after(0.5) == ""


def test_a_changing_title_updates_the_name_at_most_once_a_second() -> None:
    term = Terminal()
    term.run("claude")
    term.title("one")
    term.after(1.5)
    term.title("two")
    assert term.after(0.9) == "one"
    assert term.after(0.1) == "two"
    term.title("three")
    assert term.after(0.5) == "two"


def test_a_title_of_status_glyphs_alone_leaves_the_command() -> None:
    term = Terminal()
    term.run("claude")
    term.title("\u2733")
    assert term.after(1.5) == "claude"


def test_a_next_program_must_lead_as_long_and_forgets_the_earlier_title() -> None:
    term = Terminal()
    term.run("vim", pid=20)
    term.title("notes.md")
    term.after(1.5)
    term.run("top", pid=21)
    assert term.after(1.4) == "notes.md"
    assert term.after(0.1) == "top"


def test_a_shell_started_from_the_shell_is_not_a_program() -> None:
    term = Terminal()
    term.run("zsh", pid=30)
    assert term.after(5.0) == ""


def test_an_unread_leader_changes_nothing() -> None:
    term = Terminal()
    term.run("vim")
    term.after(2.0)
    term.follower.observe(ForegroundProgram.none())
    term.clock.now += 5.0
    assert term.follower.current() == "vim"
