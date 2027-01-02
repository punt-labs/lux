"""Authoritative terminal state owned by a process, never by a viewer."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.pty.hold_rule import HoldRule
from punt_lux.pty.program_exit import ProgramExit
from punt_lux.pty.session_lifecycle import SessionLifecycle
from punt_lux.pty.session_screen import SessionScreen
from punt_lux.pty.session_state import SessionState
from punt_lux.pty.working_folder import WorkingFolder
from punt_lux.terminal.output import OutputChunk
from punt_lux.terminal.snapshot_encoding import SnapshotEncoding
from punt_lux.wire.stream.folder_reply import FolderReply

if TYPE_CHECKING:
    from punt_lux.pty.process_port import ProcessPort
    from punt_lux.pty.program_watch import ProgramWatch
    from punt_lux.pty.record_fields import RecordFields
    from punt_lux.pty.session_name import SessionName
    from punt_lux.pty.session_spec import SessionSpec
    from punt_lux.terminal.output import SessionSnapshot
    from punt_lux.wire.model.messages.menu import ThemeName


class TerminalSession:
    """One held program plus Ghostty state and an output byte position."""

    _spec: SessionSpec
    _process: ProcessPort
    _screen: SessionScreen
    _lifecycle: SessionLifecycle
    _exit: ProgramExit
    _watch: ProgramWatch

    def __new__(
        cls,
        spec: SessionSpec,
        process: ProcessPort,
        watch: ProgramWatch,
        screen: SessionScreen | None = None,  # None: nothing printed yet
    ) -> Self:
        self = super().__new__(cls)
        self._spec = spec
        self._process = process
        self._screen = screen or SessionScreen.blank(process, spec.cols, spec.rows)
        self._lifecycle = SessionLifecycle(spec.name, process)
        rule = HoldRule(spec.launcher.command)
        self._exit = ProgramExit(process, self._lifecycle, rule)
        self._watch = watch
        self._screen.on_title(watch.note_title)
        return self

    @property
    def inherited_descriptors(self) -> tuple[int, ...]:
        """What a hand-over to new daemon code must leave open."""
        return self._process.inherited_descriptors

    def record(self) -> dict[str, object]:
        """Return everything new daemon code needs to hold this session.

        Raises:
            SnapshotError: The screen cannot be cut mid-sequence.
        """
        return {
            "spec": self._spec.record(),
            "process": self._process.record(),
            "watch": self._watch.record(),
            "screen": self._screen.record(),
            "state": self._lifecycle.state.value,
            "exit": self._exit.record(),
        }

    def resume(self, fields: RecordFields) -> None:
        """Take back how far a session had got before this code started."""
        self._lifecycle.state = SessionState(fields.text("state"))
        self._exit.resume(fields.child("exit"))

    @property
    def unrestored(self) -> str:
        """Why the screen handed over would not restore; empty when it did."""
        return self._screen.unrestored

    @property
    def name(self) -> str:
        return self._spec.name

    @property
    def label(self) -> str:
        return self._watch.naming.label

    @property
    def naming(self) -> SessionName:
        """The names this session holds."""
        return self._watch.naming

    def followed_name(self) -> str:
        """Return the name its foreground program gives it now; empty for none."""
        return self._watch.name()

    @property
    def position(self) -> int:
        return self._screen.position

    @property
    def ended(self) -> bool:
        return self._lifecycle.state is SessionState.EXITED

    @property
    def running(self) -> bool:
        return self._lifecycle.state is SessionState.RUNNING

    @property
    def live(self) -> bool:
        """Whether the session keeps its frame: still running, or held."""
        return self._lifecycle.state in (SessionState.RUNNING, SessionState.HELD)

    @property
    def finished(self) -> bool:
        """Whether the program ended or its IO failed: nothing more will be output."""
        return self._lifecycle.state in (SessionState.EXITED, SessionState.FAILED)

    def wake_descriptors(self) -> tuple[int, ...]:
        """Descriptors that should wake the daemon: only while this session reads."""
        return self._process.wake_descriptors() if self.running else ()

    def pump(self) -> OutputChunk:
        """Keep parsing while no viewer is attached; output remains sequenced."""
        start = self._screen.position
        self._lifecycle.pump()
        if self._lifecycle.state in (SessionState.CLOSED, SessionState.FAILED):
            return OutputChunk(self.name, start, b"")
        self._check_usable()
        with self._lifecycle:
            data = self._process.pump() + self._exit.notice()
            if data:
                self._screen.feed(data)
                self._watch.fed(self._screen.io)
        return OutputChunk(self.name, start, data)

    def wear(self, theme: ThemeName) -> None:
        """Wear ``theme``, telling a running program that asked to be told."""
        if not self.live:
            return
        owed = self._screen.wear(theme)
        if owed and self.running:
            with self._lifecycle:
                self._process.write(owed)

    def capture(
        self, encoding: SnapshotEncoding = SnapshotEncoding.BINARY
    ) -> SessionSnapshot:
        """Capture bytes and the cut atomically in this single-threaded core.

        BINARY raises ``SnapshotError`` mid-sequence once continuation tracking
        is exhausted. VT repaints the visible screen and works in any parser
        state, but raises ``SnapshotError`` if the formatted screen exceeds the
        snapshot size limit.

        Raises:
            RuntimeError: The session is closed or failed.
            SnapshotError: The cut cannot be made in this encoding.
        """
        self._check_usable()
        return self._screen.snapshot(self.name, encoding)

    def write(self, data: bytes) -> None:
        self._check_usable()
        if self._lifecycle.state is SessionState.RUNNING:
            self._process.write(data)

    def resize(self, cols: int, rows: int) -> bool:
        """Resize to ``cols`` x ``rows``; return whether the size changed."""
        self._check_usable()
        if self._screen.size == (cols, rows):
            return False
        with self._lifecycle:
            self._process.resize(cols, rows)
            self._screen.resize(cols, rows)
        return True

    def working_folder(self) -> FolderReply:
        """Return the folder the program in front is in, or why there is none."""
        if not self.running:
            return FolderReply(problem="ended")
        return WorkingFolder.of(self._process.foreground(), self._process.pid)

    @property
    def pid(self) -> int:
        """The process id of the program this session runs."""
        return self._process.pid

    def identity(self) -> dict[str, object]:
        """Return the fields that name this session in a listing."""
        return {**self._spec.identity(), "label": self._watch.naming.label}

    def lifetime(self) -> dict[str, object]:
        """Return how long the session has run, for a viewer attaching to it."""
        return self._spec.lifetime()

    def describe(self) -> dict[str, object]:
        return {
            **self.identity(),
            "pid": self._process.pid,
            "position": self._screen.position,
            "ended": self.ended,
            "state": self._lifecycle.state.value,
            "exit_code": self._process.exit_code,
        }

    def close(self, until: float | None = None) -> ProcessPort:
        """Close resources on explicit termination or daemon shutdown.

        ``until`` is a ``time.monotonic`` deadline the process signals keep.
        """
        self._process.close(until=until)
        self._screen.close()
        self._lifecycle.state = SessionState.CLOSED
        return self._process

    def _check_usable(self) -> None:
        if self._lifecycle.state in (SessionState.CLOSED, SessionState.FAILED):
            raise RuntimeError(f"terminal session is {self._lifecycle.state.value}")
