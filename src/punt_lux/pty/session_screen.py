"""One session's screen: the parser, what it wears and how much it has read."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from punt_lux.pty.colour_askers import ColourAskers
from punt_lux.pty.record_fields import RecordFields
from punt_lux.pty.session_appearance import SessionAppearance
from punt_lux.terminal.ffi_snapshot import SnapshotError
from punt_lux.terminal.ffi_terminal import TerminalIO
from punt_lux.terminal.output import SessionSnapshot
from punt_lux.terminal.snapshot import (
    restore_tracked,
    snapshot_version,
    tracked_terminal,
)
from punt_lux.terminal.snapshot_encoding import SnapshotEncoding

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.pty.process_port import ProcessPort
    from punt_lux.terminal.ffi import Terminal
    from punt_lux.wire.model.messages.menu import ThemeName

logger = logging.getLogger(__name__)


@final
class SessionScreen:
    """Ghostty state, its colours and the output position, cut together."""

    _term: TerminalIO
    _askers: ColourAskers
    _appearance: SessionAppearance
    _position: int
    _lost: str  # why a handed-over screen would not restore; empty when it did

    def __new__(
        cls, term: Terminal, process: ProcessPort, theme: ThemeName = "dark"
    ) -> Self:
        self = super().__new__(cls)
        self._term = TerminalIO(term)
        # Only the authority answers program queries, never Display replicas.
        self._askers = ColourAskers(process)
        self._term.on_reply(self._askers.reply)
        self._appearance = SessionAppearance(self._term.native, theme, self._askers)
        self._position, self._lost = 0, ""
        return self

    @classmethod
    def blank(cls, process: ProcessPort, cols: int, rows: int) -> Self:
        """Return the empty screen of a program that has printed nothing."""
        return cls(tracked_terminal(cols, rows), process)

    @classmethod
    def restored(cls, process: ProcessPort, fields: RecordFields) -> Self:
        """Return the screen a hand-over record holds, answering to ``process``.

        One that will not restore comes back blank, saying so, at the recorded
        size, theme and position: its program is worth more than its screen.
        """
        theme: ThemeName = "light" if fields.text("theme") == "light" else "dark"
        data = fields.blob("screen")
        cols, rows = fields.integer("cols"), fields.integer("rows")
        try:
            term, lost = restore_tracked(data), ""
        except SnapshotError as error:
            logger.exception("A terminal's screen could not be restored")
            term, lost = tracked_terminal(cols, rows), str(error)
        self = cls(term, process, theme)
        self._askers.remember(fields.integers("askers"))
        self._position, self._lost = fields.integer("position"), lost
        if lost:  # past ``feed``: these bytes are not the program's output
            self._term.feed(b"[the screen could not be restored]\r\n")
        return self

    def record(self) -> dict[str, object]:
        """Return the screen for a hand-over.

        Raises:
            SnapshotError: The screen cannot be cut mid-sequence.
        """
        data = SnapshotEncoding.BINARY.serialize(self._term.native)
        return {
            **self._appearance.record(),
            "position": self._position,
            "cols": self.size[0],
            "rows": self.size[1],
            "screen": RecordFields.encoded(data),
        }

    @property
    def io(self) -> TerminalIO:
        return self._term

    @property
    def unrestored(self) -> str:
        return self._lost

    @property
    def position(self) -> int:
        return self._position

    @property
    def size(self) -> tuple[int, int]:
        return self._term.size

    def on_title(self, changed: Callable[[], None]) -> None:
        self._term.on_title(changed)

    def feed(self, data: bytes) -> None:
        """Parse the program's output and count it."""
        self._term.feed(data)
        self._position += len(data)

    def wear(self, theme: ThemeName) -> bytes:
        """Change to ``theme``; return the bytes then owed to the program."""
        return self._appearance.wear(theme)

    def resize(self, cols: int, rows: int) -> None:
        self._term.resize(cols, rows)

    def snapshot(self, name: str, encoding: SnapshotEncoding) -> SessionSnapshot:
        """Return the bytes and the cut of session ``name`` as one snapshot."""
        data = encoding.serialize(self._term.native)
        cols, rows = self._term.size
        return SessionSnapshot(
            name, self._position, cols, rows, snapshot_version(), data, encoding
        )

    def close(self) -> None:
        self._term.close()
