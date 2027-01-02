"""A scripted display for tests of the Hub's link: a dialer and its peer ends.

Each dial makes a socket pair; the Hub link gets one end and the test drives the
other (:class:`Peer`), reading what the Hub wrote and answering as a display would.
"""

from __future__ import annotations

import contextlib
import socket
import sys
import threading
import time
from typing import TYPE_CHECKING, Self, final, overload

from punt_lux.hub.handshake_outcome import HandshakeResult
from punt_lux.wire.model import (
    AcceptedMessage,
    FrameReader,
    PingMessage,
    PongMessage,
    ReadyMessage,
    SceneMessage,
    encode_message,
    message_from_dict,
)
from punt_lux.wire.model.messages.wire_vocabulary import CLIENT_VOCABULARY

if TYPE_CHECKING:
    from collections.abc import Buffer, Callable, Generator

    from punt_lux.wire.model import Message

__all__ = ["Call", "Display", "FlakySocket", "Peer", "Responder", "until"]


def until(condition: Callable[[], bool], timeout: float = 3.0) -> bool:
    """Poll ``condition`` until it holds or ``timeout`` passes."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.005)
    return condition()


@final
class Peer:
    """The display's end of one dialed connection."""

    _sock: socket.socket
    _reader: FrameReader
    _pending: list[tuple[int, Message]]
    _last_seq: int
    __slots__ = ("_last_seq", "_pending", "_reader", "_sock")

    def __new__(cls, sock: socket.socket) -> Self:
        self = super().__new__(cls)
        self._sock = sock
        self._reader = FrameReader()
        self._pending = []
        self._last_seq = 0
        return self

    @property
    def last_seq(self) -> int:
        """The number of the last frame read."""
        return self._last_seq

    def read(self, count: int = 1, timeout: float = 3.0) -> list[Message]:
        """Read ``count`` messages the Hub wrote, in order; fewer if time runs out."""
        return [m for _, m in self.read_numbered(count, timeout)]

    def read_numbered(
        self, count: int = 1, timeout: float = 3.0
    ) -> list[tuple[int, Message]]:
        """Like :meth:`read`, with the number each frame carries."""
        deadline = time.monotonic() + timeout
        while len(self._pending) < count:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            self._sock.settimeout(remaining)
            try:
                chunk = self._sock.recv(65536)
            except TimeoutError:
                break
            if not chunk:
                break
            self._reader.feed(chunk)
            for raw in CLIENT_VOCABULARY.admitted(self._reader.drain()):
                self._pending.append((raw["seq"], message_from_dict(raw)))
        taken, self._pending = self._pending[:count], self._pending[count:]
        if taken:
            self._last_seq = taken[-1][0]
        return taken

    def accept(self, *seqs: int) -> None:
        """Write an accept for each frame number, as the display would."""
        self.send(*(AcceptedMessage(seq=seq) for seq in seqs))

    def accept_read(self, count: int = 1) -> list[Message]:
        """Read ``count`` frames and accept each; return the messages."""
        numbered = self.read_numbered(count)
        self.accept(*(seq for seq, _ in numbered))
        return [m for _, m in numbered]

    def send(self, *messages: Message) -> None:
        """Write replies, as the display would."""
        for message in messages:
            self._sock.sendall(encode_message(message))

    def send_raw(self, data: bytes) -> None:
        """Write bytes as they are."""
        self._sock.sendall(data)

    @property
    def raw(self) -> socket.socket:
        """The display's own socket, for a test that reads it by hand."""
        return self._sock

    def close(self) -> None:
        """Hang up, as a display that went away."""
        self._sock.close()


@final
class FlakySocket(socket.socket):
    """A socket that fails or times out its next ``send`` when told to."""

    _pid: int
    _active: int
    _guard: threading.Lock
    fail_next_send: bool
    time_out_next_send: bool
    overlaps: int
    reader_overlaps: int
    _reading: int

    @classmethod
    def over(cls, sock: socket.socket, pid: int = 0) -> Self:
        """Take over ``sock``'s connection; ``sock`` itself is then closed."""
        timeout = sock.gettimeout()
        self = cls(sock.family, sock.type, sock.proto, fileno=sock.detach())
        self.settimeout(timeout)
        self._pid = pid
        self._active = 0
        self._guard = threading.Lock()
        self.fail_next_send = False
        self.time_out_next_send = False
        self.overlaps = 0
        self.reader_overlaps = 0
        self._reading = 0
        return self

    @overload
    def getsockopt(self, level: int, optname: int, /) -> int: ...
    @overload
    def getsockopt(self, level: int, optname: int, buflen: int, /) -> bytes: ...
    def getsockopt(self, level: int, optname: int, buflen: int = 0, /) -> int | bytes:
        """Name the Display's process, when the test gave it one."""
        if not buflen:
            return super().getsockopt(level, optname)
        if self._pid:
            return self._pid.to_bytes(4, sys.byteorder).ljust(buflen, b"\0")
        return super().getsockopt(level, optname, buflen)

    def send(self, data: Buffer, flags: int = 0, /) -> int:
        """Raise once, if told to, before writing anything; else send what fits."""
        if (
            self.time_out_next_send
        ):  # backpressure that never lets up: the deadline ends it
            msg = "the send would block"
            raise BlockingIOError(msg)
        if self.fail_next_send:
            self.fail_next_send = False
            msg = "the socket fell over"
            raise OSError(msg)
        with self._exclusive():
            return super().send(data, flags)

    def recv(self, size: int, flags: int = 0, /) -> bytes:
        """Read, counting a read that overlaps a write (a TLS socket forbids it)."""
        with self._guard:
            self._reading += 1
            if self._reading > 1:
                self.reader_overlaps += 1
        try:
            with self._exclusive():
                return super().recv(size, flags)
        finally:
            with self._guard:
                self._reading -= 1

    @contextlib.contextmanager
    def _exclusive(self) -> Generator[None]:
        with self._guard:
            self._active += 1
            if self._active > 1:
                self.overlaps += 1
        try:
            time.sleep(0.005)  # widen the window an unserialized caller would hit
            yield
        finally:
            with self._guard:
                self._active -= 1


@final
class Display:
    """A dialer over socket pairs: ``peers[i]`` is the display end of dial ``i``.

    Both ends of a pair live in this process, so ``pid`` says which Display the
    next dial reaches; zero leaves the pair's own answer.
    """

    peers: list[Peer]
    sockets: list[FlakySocket]
    dials: int
    pid: int

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.peers = []
        self.sockets = []
        self.dials = 0
        self.pid = 0
        return self

    def dial(self, connect_timeout: float) -> HandshakeResult:
        """Hand the Hub one end of a new pair."""
        ours, theirs = socket.socketpair()
        self.dials += 1
        flaky = FlakySocket.over(ours, self.pid)
        self.sockets.append(flaky)
        self.peers.append(Peer(theirs))
        return HandshakeResult(
            sock=flaky,
            endpoint=f"pair-{self.dials}",
            ready=ReadyMessage(),
        )

    @property
    def peer(self) -> Peer:
        """The display end of the latest dial."""
        return self.peers[-1]

    def close(self) -> None:
        """Hang up every peer."""
        for peer in self.peers:
            try:
                peer.close()
            except OSError:
                continue


@final
class SteadyDrain:
    """A peer that reads a little, again and again: slow, but never stopped.

    Its two ends are small buffers (the writer's send buffer, this end's receive
    buffer), so each read frees room the writer can use at once: the write takes many
    times a short deadline, with no gap anywhere near it.
    """

    _sock: socket.socket
    _chunk: int
    _every: float
    _stop: threading.Event
    _thread: threading.Thread
    __slots__ = ("_chunk", "_every", "_sock", "_stop", "_thread")

    def __new__(
        cls,
        reader: socket.socket,
        writer: socket.socket,
        *,
        chunk: int = 4096,
        every: float = 0.03,
    ) -> Self:
        self = super().__new__(cls)
        self._sock = reader
        self._chunk = chunk
        self._every = every
        self._stop = threading.Event()
        writer.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, chunk)
        reader.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, chunk)
        self._thread = threading.Thread(target=self._run, daemon=True)
        return self

    def __enter__(self) -> Self:
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._stop.set()
        self._thread.join(2.0)

    def _run(self) -> None:
        while not self._stop.is_set():
            self._sock.settimeout(0.02)
            with contextlib.suppress(OSError):
                self._sock.recv(self._chunk)
            self._stop.wait(self._every)


@final
class Call[T]:
    """A call running on its own thread; its result or its exception, afterwards."""

    _thread: threading.Thread
    _result: list[T]
    _error: list[BaseException]
    __slots__ = ("_error", "_result", "_thread")

    def __new__(cls, fn: Callable[[], T]) -> Self:
        self = super().__new__(cls)
        self._result = []
        self._error = []

        def run() -> None:
            try:
                self._result.append(fn())
            except BaseException as exc:  # noqa: BLE001 - handed to the test thread
                self._error.append(exc)

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()
        return self

    @property
    def done(self) -> bool:
        """Whether the call has returned or raised."""
        return not self._thread.is_alive()

    def wait(self, timeout: float = 3.0) -> bool:
        """Wait for the call to end; whether it did."""
        self._thread.join(timeout)
        return self.done

    @property
    def result(self) -> T:
        """What the call returned; fails the test if it raised or has not ended."""
        assert self.done, "the call has not ended"
        assert not self._error, f"the call raised {self._error[0]!r}"
        return self._result[0]

    @property
    def error(self) -> BaseException | None:
        """What the call raised, or ``None``."""
        assert self.done, "the call has not ended"
        return self._error[0] if self._error else None


@final
class Responder:
    """A display that answers every dial as the real one does, and can be poisoned.

    A frame is accepted on receipt and a ping is answered with its pong. A scene
    named in ``poison`` is read and never accepted: the display hangs up on it, a
    frame after it read the scene.

    ``at_swap`` models a Display that holds accepts until a swap, which the shipped
    Display does not do: it accepts each frame as it reads it. Tests use it to hold
    frames unaccepted.

    With ``at_swap`` the display's accepts lag: from the first scene a dial has not
    yet had accepted, every frame's accept is held until ``swap()`` sends them in
    order. ``swap()`` is called by the test, or by the responder itself once it has
    been idle for ``swap_after`` seconds (``auto_swap``). A held poison scene hangs
    the display up at ``swap()`` with every held accept unsent. ``seen`` lists every
    scene the display read, in order.
    """

    _display: Display
    _poison: frozenset[str]
    _at_swap: bool
    _swap_after: float | None
    _stop: threading.Event
    _thread: threading.Thread
    _held: list[tuple[Peer, int, str | None]]
    _guard: threading.Lock
    seen: list[str]

    def __new__(
        cls,
        display: Display,
        poison: frozenset[str] = frozenset(),
        *,
        at_swap: bool = False,
        auto_swap: bool = True,
        swap_after: float = 0.03,
    ) -> Self:
        self = super().__new__(cls)
        self._display = display
        self._poison = poison
        self._at_swap = at_swap
        self._swap_after = swap_after if at_swap and auto_swap else None
        self._stop = threading.Event()
        self._held = []
        self._guard = threading.Lock()
        self.seen = []
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        """Stop answering; the dials stay as they are."""
        self._stop.set()
        self._thread.join(timeout=2.0)

    def swap(self) -> None:
        """Send every held accept in order, or hang up on a held poison scene."""
        with self._guard:
            held, self._held = self._held, []
        if any(scene in self._poison for _, _, scene in held if scene is not None):
            self._display.close()  # the crash is the accept that never comes
            return
        for peer, seq, _ in held:
            with contextlib.suppress(OSError):
                peer.accept(seq)

    @property
    def held(self) -> list[str]:
        """The scenes read and not yet accepted, in receipt order."""
        with self._guard:
            return [scene for _, _, scene in self._held if scene is not None]

    def _serve(self) -> None:
        quiet_since = time.monotonic()
        while not self._stop.is_set():
            idle = True
            for peer in list(self._display.peers):
                try:
                    numbered = peer.read_numbered(1, timeout=0.002)
                except OSError:
                    continue  # a peer this display already hung up on
                for seq, message in numbered:
                    idle = False
                    self._answer(peer, seq, message)
            if not idle:
                quiet_since = time.monotonic()
                continue
            if (
                self._swap_after is not None
                and self.held
                and time.monotonic() - quiet_since >= self._swap_after
            ):
                self.swap()
            time.sleep(0.002)

    def _answer(self, peer: Peer, seq: int, message: Message) -> None:
        with contextlib.suppress(OSError):
            scene = message.id if isinstance(message, SceneMessage) else None
            if scene is not None:
                self.seen.append(scene)
                if scene in self._poison and not self._at_swap:
                    peer.close()
                    return
            if self._at_swap and (scene is not None or self._is_held(peer)):
                with self._guard:
                    self._held.append((peer, seq, scene))
            else:
                peer.accept(seq)
            if isinstance(message, PingMessage):
                peer.send(PongMessage(ts=message.ts))

    def _is_held(self, peer: Peer) -> bool:
        with self._guard:
            return any(held is peer for held, _, _ in self._held)
