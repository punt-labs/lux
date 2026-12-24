"""The Display's replicas of daemon-owned terminals, fed by the connection thread.

The socket to luxd-pty belongs to the connection thread (``TerminalLink``). This
pool is the render thread's side: it applies the frames the thread read, speaks
the hello/attach protocol through the handoff's outbox, and never touches a socket.
"""

from __future__ import annotations

import time
from collections.abc import Collection
from itertools import count
from typing import TYPE_CHECKING, Self, assert_never

from punt_lux.display.connection.link_arrivals import (
    TerminalDown,
    TerminalFrames,
    TerminalUp,
)
from punt_lux.display.terminal.attachment_requests import AttachmentRequests
from punt_lux.display.terminal.hello_refused_error import HelloRefusedError
from punt_lux.display.terminal.idling_decision import IdlingDecision
from punt_lux.display.terminal.pool_link import PoolLink
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.wire.stream.frames import Frame, FrameKind

if TYPE_CHECKING:
    from punt_lux.display.handoff import Handoff
    from punt_lux.display.theme.terminal_colours import TerminalColours

_DEAD_PHASES = (RemotePhase.FAILED, RemotePhase.CLOSED)


class RemotePool:
    _link: PoolLink
    _sessions: dict[str, RemoteSession]
    _channels: dict[int, RemoteSession]
    _released: set[int]
    _requests: AttachmentRequests
    _ids: count[int]
    _refused: tuple[RemoteSession, ...]  # sessions failed by the last refusal
    _last_output_at: float
    _colours: TerminalColours

    def __new__(cls, handoff: Handoff) -> Self:
        self = super().__new__(cls)
        self._link = PoolLink(handoff)
        self._sessions, self._channels = {}, {}
        self._released = set()
        self._requests = AttachmentRequests(self._link.send, self._released.add)
        self._ids = count(1)
        self._refused = ()
        self._last_output_at = 0
        self._colours = LuxTheme.black_is_black().terminal
        return self

    def pump_frame(self) -> IdlingDecision:
        """Attach what is due and report what this frame saw of terminal output."""
        if self._link.is_up:
            for session in self._requests.due():
                self._attach(session)
        return IdlingDecision(
            busy=self._link.take_busy(),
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
        session = RemoteSession(name, command, self._link.send, self._colours)
        self._sessions[name] = session
        self._link.want()
        if self._requests.ready:
            self._attach(session)
        return session

    def wear(self, colours: TerminalColours) -> None:
        """Repaint every replica, and dress the ones opened from now on."""
        self._colours = colours
        for session in self._sessions.values():
            session.view.wear(colours)

    def retain_only(self, names: Collection[str]) -> None:
        """Release every replica whose element no longer names it.

        When no replica is left the idle connection is closed: the daemon frees
        every viewer bound to it when the socket drops, which also covers an
        attach still queued or in flight (docs/specs/terminal_reopen.tex, goal O).
        """
        for name in [n for n in self._sessions if n not in names]:
            self._drop(self._sessions.pop(name))
        if not self._sessions:
            self._release_daemon()

    def apply(self, arrival: TerminalUp | TerminalFrames | TerminalDown) -> None:
        """Apply one arrival from the terminal link; ignore a link given up since."""
        if not self._link.accepts(arrival.link_id):
            return
        match arrival:
            case TerminalUp():
                self._up()
            case TerminalFrames(frames=frames):
                self._received(frames)
            case TerminalDown(message=message):
                self._down(message)
            case _:
                assert_never(arrival)

    def _up(self) -> None:
        """Say hello on a new connection, reviving sessions a refusal failed."""
        self._link.up()
        for session in self._refused:
            if session.phase is RemotePhase.FAILED:
                session.disconnected("reconnecting to luxd-pty")
        self._refused = ()
        self._requests.hello(next(self._ids))

    def _received(self, frames: tuple[Frame, ...]) -> None:
        """Apply the frames the connection thread read from the daemon."""
        try:
            for frame in frames:
                self._receive(frame)
        except (OSError, EOFError, ValueError, RuntimeError, BufferError) as error:
            self._failed(error)
            return
        self._link.note_output()
        self._last_output_at = time.monotonic()

    def _down(self, message: str) -> None:
        """Mark every session disconnected: the link is gone."""
        self._forget_connection()
        self._requests.disconnect(tuple(self._sessions.values()), message)

    def send(self, frame: Frame) -> None:
        self._link.send(frame)

    def close(self) -> None:
        self._release_daemon()
        for session in self._sessions.values():
            session.close()
        self._sessions.clear()

    def _release_daemon(self) -> None:
        self._link.release()
        self._forget_connection()
        self._requests.reset()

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
            self._link.establish()
            for session in self._sessions.values():
                self._attach(session)
        elif pending is not None:
            if pending.channel in self._channels:
                raise ValueError("duplicate terminal channel")
            self._channels[pending.channel] = pending

    def _failed(self, error: Exception) -> None:
        """Ask for a redial after a stream the daemon should not have sent.

        A refused hello fails the live sessions for good; anything else leaves
        them to reconnect. Either way the sessions show the message the
        connection thread reports back with the new link.
        """
        self._forget_connection()
        is_refusal = isinstance(error, HelloRefusedError)
        if is_refusal:
            self._refused = tuple(
                s for s in self._sessions.values() if s.phase not in _DEAD_PHASES
            )
            for session in self._refused:
                session.fail(str(error))
        self._requests.reset()
        self._link.drop(str(error), is_refusal=is_refusal)

    def _forget_connection(self) -> None:
        self._link.down()
        self._channels.clear()
        self._released.clear()
