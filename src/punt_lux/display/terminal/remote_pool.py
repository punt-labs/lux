"""Connect Display directly to luxd-pty's local Unix socket.

LUX_PTY_SOCKET overrides ~/.punt-labs/lux/pty/luxd-pty.sock; Hub routing is the target.
"""

from __future__ import annotations

import time
from collections.abc import Collection
from itertools import count
from pathlib import Path
from typing import TYPE_CHECKING, Self

from punt_lux.display.terminal.attachment_requests import AttachmentRequests
from punt_lux.display.terminal.idling_decision import IdlingDecision
from punt_lux.display.terminal.redial_policy import RedialPolicy
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.wire.stream.frames import Frame, FrameKind

if TYPE_CHECKING:
    from punt_lux.terminal.connection import TerminalConnection


class RemotePool:
    _path: Path
    _sessions: dict[str, RemoteSession]
    _channels: dict[int, RemoteSession]
    _released: set[int]
    _requests: AttachmentRequests
    _connection: TerminalConnection | None
    _ids: count[int]
    _last_output_at: float
    _redial: RedialPolicy

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._path = path
        self._sessions, self._channels = {}, {}
        self._released = set()
        self._requests = AttachmentRequests(self.send, self._released.add)
        self._connection = None
        self._ids = count(1)
        self._last_output_at = 0
        self._redial = RedialPolicy(path)
        return self

    @classmethod
    def default(cls) -> Self:
        return cls(LuxHome.display_pty_socket())

    def pump_frame(self) -> IdlingDecision:
        """Pump once and report what this frame saw of terminal output."""
        return IdlingDecision(
            busy=self.pump(0.006),
            has_live_session=self._has_live_session,
            quiet_for=time.monotonic() - self._last_output_at,
        )

    @property
    def _has_live_session(self) -> bool:
        now = time.monotonic()
        return any(s.pins_frame_rate(now) for s in self._sessions.values())

    def get(self, name: str, command: str) -> RemoteSession:
        if (existing := self._sessions.get(name)) is not None:
            return existing
        session = RemoteSession(name, command, self.send)
        self._sessions[name] = session
        if self._requests.ready:
            self._attach(session)
        return session

    def retain_only(self, names: Collection[str]) -> None:
        """Release every replica whose element no longer names it.

        When no replica is left the idle connection is closed: the daemon frees
        every viewer bound to it when the socket drops, which also covers an
        attach still queued or in flight (docs/terminal_reopen.tex, goal O).
        """
        for name in [n for n in self._sessions if n not in names]:
            self._drop(self._sessions.pop(name))
        if not self._sessions and self._connection is not None:
            self._connection.drain(0.05)
            self._reset_connection()
            self._requests.reset()

    def pump(self, budget_s: float = 0.003) -> bool:
        if not self._sessions:
            return False
        try:
            self._ensure_connection()
            if self._connection is None:
                return False
            for session in self._requests.due():
                self._attach(session)
            frames = self._connection.pump(budget_s)
            for frame in frames:
                self._receive(frame)
            if frames:
                self._last_output_at = time.monotonic()
            return bool(frames)
        except (OSError, EOFError, ValueError, RuntimeError, BufferError) as error:
            self._failed(error)
            return False

    def send(self, frame: Frame) -> None:
        if self._connection is not None:
            try:
                self._connection.queue(frame)
            except (OSError, BufferError) as error:
                self._failed(error)

    def close(self) -> None:
        self._reset_connection()
        self._requests.reset()
        for session in self._sessions.values():
            session.close()
        self._sessions.clear()

    def _drop(self, session: RemoteSession) -> None:
        """Close one replica and tell the daemon to drop its viewer binding.

        The daemon may already have frames in flight for the channel, so it
        is remembered as released and its late frames are ignored.
        """
        if (channel := session.channel) in self._channels:
            self.send(Frame(channel, FrameKind.CLOSE, b""))
            del self._channels[channel]
            self._released.add(channel)
        self._requests.forget(session)
        session.close()

    def _attach(self, session: RemoteSession) -> None:
        self._requests.attach(next(self._ids), session)

    def _ensure_connection(self) -> None:
        if self._connection is None and (dialled := self._redial.dial()) is not None:
            self._connection = dialled
            self._requests.hello(next(self._ids))

    def _receive(self, frame: Frame) -> None:
        if frame.channel == 0:
            self._reply(frame.payload)
            return
        if (session := self._channels.get(frame.channel)) is None:
            if frame.channel not in self._released:
                raise ValueError("unexpected terminal channel")
            if frame.kind is FrameKind.CLOSE:
                self._released.discard(frame.channel)
            return
        session.receive(frame)
        if frame.kind is FrameKind.CLOSE:
            self._channels.pop(frame.channel)

    def _reply(self, data: bytes) -> None:
        ready = self._requests.ready
        pending = self._requests.receive(data)
        if not ready and self._requests.ready:
            self._redial.connected()
            for session in self._sessions.values():
                self._attach(session)
        elif pending is not None:
            if pending.channel in self._channels:
                raise ValueError("duplicate terminal channel")
            self._channels[pending.channel] = pending

    def _failed(self, error: Exception) -> None:
        """Reconnect soon after a failure; after a refused hello, wait for a change."""
        self._reset_connection()
        sessions = tuple(self._sessions.values())
        self._requests.disconnect(sessions, self._redial.failed(error, sessions))

    def _reset_connection(self) -> None:
        if self._connection is not None:
            self._connection.close()
        self._connection = None
        self._channels.clear()
        self._released.clear()
