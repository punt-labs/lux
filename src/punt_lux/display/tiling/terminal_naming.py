"""TerminalNaming -- the field that renames a terminal, while it is open."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.theme.name_field import NameField
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.stream.rename_request import Renamed, RenameRequest

if TYPE_CHECKING:
    from punt_lux.display.terminal.daemon_terminal import DaemonTerminal
    from punt_lux.display.tiling.frame_port import FramePort
    from punt_lux.wire.stream.rename_request import RenameAnswer

__all__ = ["TerminalEdit", "TerminalNaming"]


@final
class TerminalEdit:
    """One open field: whose name it is, and where its answer stands."""

    _frame: HubScopedKey
    _terminal: DaemonTerminal
    _field: NameField
    _is_awaiting: bool
    _refusal: str
    __slots__ = ("_field", "_frame", "_is_awaiting", "_refusal", "_terminal")

    def __new__(
        cls, frame: HubScopedKey, terminal: DaemonTerminal, field: NameField
    ) -> Self:
        self = super().__new__(cls)
        self._frame = frame
        self._terminal = terminal
        self._field = field
        self._is_awaiting, self._refusal = False, ""
        return self

    @property
    def frame(self) -> HubScopedKey:
        """Return the frame whose name is being typed."""
        return self._frame

    @property
    def terminal(self) -> DaemonTerminal:
        """Return the daemon terminal the name belongs to."""
        return self._terminal

    @property
    def field(self) -> NameField:
        """Return the field being typed in."""
        return self._field

    @property
    def is_awaiting(self) -> bool:
        """Return whether a name has been sent and not yet answered."""
        return self._is_awaiting

    @property
    def refusal(self) -> str:
        """Return why the last name was not taken; empty when none was refused."""
        return self._refusal

    def sent(self) -> None:
        """Lock the field while its name is with the daemon."""
        self._is_awaiting, self._refusal = True, ""
        self._field.reopen(is_locked=True)

    def refused(self, reason: str) -> None:
        """Show ``reason`` and take changes again."""
        self._is_awaiting, self._refusal = False, reason
        self._field.unlock()


@final
class TerminalNaming:
    """Own the open terminal field, and what opens, sends, settles and cancels it.

    The daemon answers later; the field waits, locked, and no frame is held up.
    """

    _LIMIT: ClassVar[int] = RenameRequest.MAX_SENT

    _port: FramePort
    _edit: TerminalEdit | None  # PY-TS-14 OK: None is no field open
    __slots__ = ("_edit", "_port")

    def __new__(cls, port: FramePort) -> Self:
        self = super().__new__(cls)
        self._port = port
        self._edit = None
        return self

    @property
    def edit(self) -> TerminalEdit | None:  # PY-TS-14 OK: None is no field open
        """Return the open field and what it is for."""
        return self._edit

    @property
    def frame(self) -> HubScopedKey | None:  # PY-TS-14 OK: None is no field open
        """Return the frame whose name is being typed."""
        return None if self._edit is None else self._edit.frame

    @property
    def is_naming(self) -> bool:
        """Return whether a terminal's name is being typed."""
        return self._edit is not None

    def open_field(
        self,
        frame: HubScopedKey | None,  # PY-TS-14 OK: an empty Room selects nothing
    ) -> None:
        """Open a field on ``frame``'s name if it is a daemon terminal's window."""
        if frame is None or (self._edit is not None and self._edit.frame == frame):
            return
        if (terminal := self._port.terminal_of(frame)) is None:
            return
        field = NameField(terminal.label, self._LIMIT)
        self._edit = TerminalEdit(frame, terminal, field)

    def settle_name(self) -> None:
        """Act on an edit that has ended: send a changed name, or close."""
        edit = self._edit
        if edit is None or edit.field.outcome == "editing":
            return
        if edit.field.outcome == "cancelled":
            self._edit = None
        elif edit.is_awaiting:  # one request at a time
            edit.field.reopen(is_locked=True)
        elif edit.field.text == edit.terminal.label:
            self._edit = None
        else:
            self._send(edit)

    def cancel_name(self) -> None:
        """Close the field, keeping the name as it was."""
        self._edit = None

    def forget(self, frame: HubScopedKey) -> None:
        """Close the field if ``frame``, which left the screen, was its frame."""
        if self._edit is not None and self._edit.frame == frame:
            self._edit = None

    def _send(self, edit: TerminalEdit) -> None:
        edit.sent()
        answer = partial(self._answered, edit)
        self._port.rename(
            HubScopedKey(edit.frame.hub, edit.terminal.session), edit.field.text, answer
        )

    def _answered(self, edit: TerminalEdit, reply: RenameAnswer) -> None:
        """Take the daemon's word; the name it took shows even if the field left."""
        if isinstance(reply, Renamed):
            self._port.retitle(edit.frame, reply.label)
            if self._edit is edit:
                self._edit = None
            return
        edit.refused(reply.reason)
