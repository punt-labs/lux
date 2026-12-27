"""The name the program leading a shell's terminal gives it, without flicker."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.pty.foreground_program import ForegroundProgram
    from punt_lux.pty.local_host import LocalHost
    from punt_lux.pty.program_title import ProgramTitle
    from punt_lux.pty.record_fields import RecordFields

_SHELL = 0  # no program leads


@final
class NameFollower:
    """Watch who leads, what title it set, and how long each has held.

    A program names the terminal once it has led for a while, the shell takes it
    back sooner, and a changing title moves the name at most once a second.
    """

    ADOPT_S: ClassVar[float] = 1.5
    RETURN_S: ClassVar[float] = 0.5
    RETITLE_S: ClassVar[float] = 1.0

    _clock: Callable[[], float]
    _shell_pid: int
    _host: LocalHost
    _leader: int  # the leading program's pid, else _SHELL
    _since: float
    _command: str
    _title: str  # set by the leading program while it led; empty when none
    _name: str
    _named_by: int  # the program ``_name`` came from
    _named_at: float

    def __new__(
        cls, clock: Callable[[], float], shell_pid: int, host: LocalHost
    ) -> Self:
        self = super().__new__(cls)
        self._clock, self._shell_pid, self._host = clock, shell_pid, host
        self._leader, self._since = _SHELL, clock()
        self._command = self._title = self._name = ""
        self._named_by, self._named_at = _SHELL, 0.0
        return self

    def record(self) -> dict[str, object]:
        """Return who leads and what it is called, for a hand-over."""
        return {
            "leader": self._leader,
            "since": self._since,
            "command": self._command,
            "title": self._title,
            "name": self._name,
            "named_by": self._named_by,
            "named_at": self._named_at,
        }

    def resume(self, fields: RecordFields) -> None:
        """Take back what was followed before this code started."""
        self._leader, self._since = fields.integer("leader"), fields.number("since")
        self._command, self._title = fields.text("command"), fields.text("title")
        self._name = fields.text("name")
        self._named_by = fields.integer("named_by")
        self._named_at = fields.number("named_at")

    def observe(self, leader: ForegroundProgram) -> None:
        """Note who leads now; a leader that could not be read is ignored."""
        if not leader.pid:
            return
        shell = leader.pid == self._shell_pid or leader.is_shell
        program = _SHELL if shell else leader.pid
        if program != self._leader:
            self._leader, self._since, self._title = program, self._clock(), ""
        self._command = leader.command

    def titled(self, leader: ForegroundProgram, title: ProgramTitle) -> None:
        """Note that a title was set while ``leader`` led; a shell's is ignored."""
        self.observe(leader)
        if leader.pid and self._leader != _SHELL:
            self._title = title.label(self._host)

    def current(self) -> str:
        """Return the name the terminal follows now; empty for none."""
        now = self._clock()
        if self._leader == _SHELL:
            if now - self._since >= self.RETURN_S:
                self._name, self._named_by = "", _SHELL
            return self._name
        wanted = self._title or self._command
        if self._leader == self._named_by:
            due = wanted != self._name and now - self._named_at >= self.RETITLE_S
        else:
            due = now - self._since >= self.ADOPT_S
        if due:
            self._name, self._named_by, self._named_at = wanted, self._leader, now
        return self._name
