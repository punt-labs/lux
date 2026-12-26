"""Authoritative terminal state owned by a process, never by a viewer."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.pty.colour_askers import ColourAskers
from punt_lux.pty.hold_rule import HoldRule
from punt_lux.pty.program_exit import ProgramExit
from punt_lux.pty.session_appearance import SessionAppearance
from punt_lux.pty.session_lifecycle import SessionLifecycle
from punt_lux.pty.session_state import SessionState
from punt_lux.terminal.ffi_terminal import TerminalIO
from punt_lux.terminal.output import OutputChunk, SessionSnapshot
from punt_lux.terminal.snapshot import snapshot_version, tracked_terminal
from punt_lux.terminal.snapshot_encoding import SnapshotEncoding

if TYPE_CHECKING:
    from punt_lux.pty.process_port import ProcessPort
    from punt_lux.pty.program_watch import ProgramWatch
    from punt_lux.pty.session_name import SessionName
    from punt_lux.pty.session_spec import SessionSpec
    from punt_lux.wire.model.messages.menu import ThemeName


class TerminalSession:
    """One held program plus Ghostty state and an output byte position."""

    _spec: SessionSpec
    _process: ProcessPort
    _term: TerminalIO
    _appearance: SessionAppearance
    _position: int
    _lifecycle: SessionLifecycle
    _exit: ProgramExit
    _watch: ProgramWatch

    def __new__(
        cls,
        spec: SessionSpec,
        process: ProcessPort,
        watch: ProgramWatch,
    ) -> Self:
        self = super().__new__(cls)
        self._spec = spec
        self._process = process
        self._term = TerminalIO(tracked_terminal(spec.cols, spec.rows))
        # Only the authority answers program queries, never Display replicas.
        askers = ColourAskers(process)
        self._term.on_reply(askers.reply)
        self._appearance = SessionAppearance(self._term.native, "dark", askers)
        self._position = 0
        self._lifecycle = SessionLifecycle(spec.name, process)
        rule = HoldRule(spec.launcher.command)
        self._exit = ProgramExit(process, self._lifecycle, rule)
        self._watch = watch
        self._term.on_title(watch.note_title)
        return self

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
        return self._position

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
        start = self._position
        self._lifecycle.pump()
        if self._lifecycle.state in (SessionState.CLOSED, SessionState.FAILED):
            return OutputChunk(self.name, start, b"")
        self._check_usable()
        with self._lifecycle:
            data = self._process.pump() + self._exit.notice()
            if data:
                self._term.feed(data)
                self._watch.fed(self._term)
                self._position += len(data)
        return OutputChunk(self.name, start, data)

    def wear(self, theme: ThemeName) -> None:
        """Wear ``theme``, telling a running program that asked to be told."""
        if not self.live:
            return
        owed = self._appearance.wear(theme)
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
        data = encoding.serialize(self._term.native)
        cols, rows = self._term.size
        return SessionSnapshot(
            self.name, self._position, cols, rows, snapshot_version(), data, encoding
        )

    def write(self, data: bytes) -> None:
        self._check_usable()
        if self._lifecycle.state is SessionState.RUNNING:
            self._process.write(data)

    def resize(self, cols: int, rows: int) -> bool:
        """Resize to ``cols`` x ``rows``; return whether the size changed."""
        self._check_usable()
        if self._term.size == (cols, rows):
            return False
        with self._lifecycle:
            self._process.resize(cols, rows)
            self._term.resize(cols, rows)
        return True

    @property
    def pid(self) -> int:
        """The process id of the program this session runs."""
        return self._process.pid

    def identity(self) -> dict[str, object]:
        """Return the fields that name this session in a listing."""
        return {**self._spec.identity(), "label": self._watch.naming.label}

    def describe(self) -> dict[str, object]:
        return {
            **self.identity(),
            "pid": self._process.pid,
            "position": self._position,
            "ended": self.ended,
            "state": self._lifecycle.state.value,
            "exit_code": self._process.exit_code,
        }

    def close(self, until: float | None = None) -> ProcessPort:
        """Close resources on explicit termination or daemon shutdown.

        ``until`` is a ``time.monotonic`` deadline the process signals keep.
        """
        self._process.close(until=until)
        self._term.close()
        self._lifecycle.state = SessionState.CLOSED
        return self._process

    def _check_usable(self) -> None:
        if self._lifecycle.state in (SessionState.CLOSED, SessionState.FAILED):
            raise RuntimeError(f"terminal session is {self._lifecycle.state.value}")
