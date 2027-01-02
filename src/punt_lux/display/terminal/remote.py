"""One Display replica of a daemon-owned session; closing it never sends kill."""

from __future__ import annotations

import json
import struct
import time
from collections.abc import Callable
from typing import Self, cast

from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.input_pauses import HubInputPauses
from punt_lux.display.terminal.pane_input import PaneInput
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.view import TerminalView
from punt_lux.kernel.peer_text import PeerText
from punt_lux.terminal.colours import TerminalColours
from punt_lux.terminal.transfer import SnapshotTransfer
from punt_lux.wire.stream.attach import AttachRequest
from punt_lux.wire.stream.control_fields import ControlFields
from punt_lux.wire.stream.frames import Frame, FrameKind

STATUS_LIMIT = 300  # the longest daemon text shown on a terminal's status line


class RemoteSession:
    _name: str
    _host: str
    _view: TerminalView
    _send: Callable[[Frame], None]
    _phase: RemotePhase
    _status: str
    _channel: int
    _transfer: SnapshotTransfer
    _shown_at: float
    _input: PaneInput
    _is_resyncing: bool  # an attached screen is being sent again

    # A session counts as on-screen only while its element keeps painting: the
    # presenter marks it shown every frame it renders, so one not marked within
    # this window is hidden and must not pin the loop at full frame rate.
    _SHOWN_GRACE_S = 0.5

    def __new__(
        cls,
        name: str,
        send: Callable[[Frame], None],
        colours: TerminalColours | None = None,  # PY-TS-14 OK: None is the default
        *,
        host: str,
        pauses: HubInputPauses | None = None,  # PY-TS-14 OK: None pauses on its own
    ) -> Self:
        AttachRequest(1, name)  # apply the daemon's public boundary locally
        self = super().__new__(cls)
        self._name, self._send = name, send
        self._host = host
        self._view = TerminalView(colours=colours)
        self._view.on_input = self.write
        self._view.on_resize = self.resize
        self._phase = RemotePhase.CONNECTING
        self._status = "connecting to the terminal service"
        self._channel = 0
        self._transfer = SnapshotTransfer(name)
        self._shown_at = 0.0
        self._input = PaneInput(pauses or HubInputPauses.alone(), name)
        self._is_resyncing = False
        return self

    def mark_shown(self) -> None:
        """Record that the element painted this session, for the idling gate."""
        self._shown_at = time.monotonic()

    @property
    def name(self) -> str:
        return self._name

    @property
    def view(self) -> TerminalView:
        return self._view

    @property
    def channel(self) -> int:
        return self._channel

    @property
    def phase(self) -> RemotePhase:
        return self._phase

    @property
    def is_attached(self) -> bool:
        """Whether a screen is up and the daemon takes input for it.

        A resize or a lagging viewer makes the daemon send the screen again on
        the same stream; keys typed meanwhile still reach the program.
        """
        return self._phase is RemotePhase.READY or self._is_resyncing

    @property
    def is_live(self) -> bool:
        """Whether daemon output may arrive on any frame."""
        return self._phase in (RemotePhase.SNAPSHOT, RemotePhase.READY)

    def pins_frame_rate(self, now: float) -> bool:
        """Whether this session must keep the loop awake: live and on screen."""
        return self.is_live and now - self._shown_at < self._SHOWN_GRACE_S

    @property
    def status(self) -> str:
        return f"{self._phase.value}: {self._status}"

    @property
    def headline(self) -> str:
        """What stands in for the screen: the session, its Hub and its status."""
        return f"Terminal {self._name} on {self._host}: {self.status}"

    def request(self, request_id: int) -> AttachRequest:
        self._input.asked()
        cols, rows = self._view.size
        return AttachRequest(request_id, self._name, cols, rows)

    def attached(self, reply: dict[str, object]) -> None:
        """Take the daemon's answer to an attach: judge the terminal, then show it."""
        self._input.attached(reply.get("age_s"))
        self.begin(reply)

    def begin(self, metadata: dict[str, object]) -> None:
        self._transfer.begin(metadata)
        self._channel = self._transfer.channel
        self._is_resyncing = self.is_attached
        self._phase = RemotePhase.SNAPSHOT

    def receive(self, frame: Frame) -> None:
        if frame.kind is FrameKind.SNAPSHOT_START:
            self.begin(self._reset_metadata(frame.payload))
        elif frame.kind is FrameKind.SNAPSHOT:
            self._collect(frame.payload)
        elif frame.kind is FrameKind.DATA:
            self._show_output(frame.payload)
        elif frame.kind is FrameKind.CLOSE:
            self._notice(frame.payload)
        else:
            raise ValueError("unsupported daemon stream frame")

    def write(self, data: bytes) -> None:
        """Send input, unless it could be the tail of a command partly lost."""
        if not self.is_attached:
            self._input.journal.dropped("not_attached")
        elif self._input.admit():
            for offset in range(0, len(data), 64 * 1024):
                payload = data[offset : offset + 64 * 1024]
                self._send(Frame(self._channel, FrameKind.DATA, payload))

    def resize(self, cols: int, rows: int) -> None:
        if self.is_attached:
            AttachRequest(1, self._name, cols=cols, rows=rows)
            self._send(
                Frame(self._channel, FrameKind.RESIZE, struct.pack("<HH", cols, rows))
            )

    def disconnected(self, message: str) -> None:
        self._input.link_lost(has_unsent=self._view.has_unsent_keys)
        self._is_resyncing = False
        self._phase = RemotePhase.DISCONNECTED
        self._status = PeerText(message).line(STATUS_LIMIT)
        self._input.journal.stopped("disconnected", self._status)
        self._channel = 0
        self._transfer.clear()

    def fail(self, message: str) -> None:
        self._is_resyncing = False
        self._phase = RemotePhase.FAILED
        self._status = PeerText(message).line(STATUS_LIMIT)
        self._input.journal.stopped("failed", self._status)

    def close(self) -> None:
        self._is_resyncing = False
        self._phase = RemotePhase.CLOSED
        self._input.journal.stopped("closed", "no longer shown by this Display")
        self._view.close()
        self._transfer.clear()

    def render_in_child(self, label: str, size: ImVec2, notice: str = "") -> None:
        self._input.judge()
        if self.is_attached:
            self._input.paint_ready(
                lambda overlay: self._view.render_in_child(label, size, overlay),
                notice,
            )
            if self._view.has_typed:
                self._input.typed_at()
        elif self._phase is RemotePhase.EXITED:
            self._view.render_in_child(label, size, self._input.ended_overlay(notice))
            if self._view.has_typed:  # no program is left to read it
                self._input.unavailable()
        else:
            self._input.unavailable()
            imgui.push_text_wrap_pos(0.0)
            imgui.text_unformatted(self.headline)
            imgui.pop_text_wrap_pos()

    def _show_output(self, data: bytes) -> None:
        if self._phase is not RemotePhase.READY:
            raise ValueError("live bytes preceded snapshot completion")
        self._input.answered(len(data))
        self._view.feed(data)
        self._acknowledge(len(data))

    def _collect(self, data: bytes) -> None:
        if self._phase is not RemotePhase.SNAPSHOT:
            raise ValueError("unexpected snapshot fragment")
        native = self._transfer.feed(data)
        self._acknowledge(len(data))
        if native is not None:
            self._view.adopt(native, is_resent=self._is_resyncing)
            self._end_resync()
            if self._transfer.ended:
                self._phase = RemotePhase.EXITED
                self._input.journal.stopped("process exited", "screen kept")
            else:
                self._phase = RemotePhase.READY

    def _end_resync(self) -> None:
        """Treat the screen as new unless the one up was only sent again."""
        if not self._is_resyncing:
            self._input.screen_replaced()
            if not self._transfer.ended:
                self._input.journal.ready()
        self._is_resyncing = False

    def _acknowledge(self, amount: int) -> None:
        if amount and self._phase in (
            RemotePhase.SNAPSHOT,
            RemotePhase.READY,
            RemotePhase.EXITED,
        ):
            self._send(
                Frame(self._channel, FrameKind.CREDIT, struct.pack("<I", amount))
            )

    def _notice(self, data: bytes) -> None:
        notice: object = json.loads(data.decode())
        if not isinstance(notice, dict):
            raise ValueError("invalid terminal close notice")
        reason = ControlFields(cast("dict[str, object]", notice)).text("reason")
        self._is_resyncing = False
        self._phase = RemotePhase.EXITED if reason == "exited" else RemotePhase.FAILED
        self._status = PeerText(reason).line(STATUS_LIMIT)
        self._input.journal.stopped(self._phase.value, self._status)
        self._transfer.clear()
        self._send(Frame(self._channel, FrameKind.CLOSE, b""))

    @staticmethod
    def _reset_metadata(data: bytes) -> dict[str, object]:
        raw: object = json.loads(data.decode())
        if not isinstance(raw, dict):
            raise ValueError("invalid snapshot reset")
        return cast("dict[str, object]", raw)
