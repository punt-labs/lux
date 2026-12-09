"""A display that answers with a scene -- or a bomb -- never reaches the decoder.

Every Hub-side read of the display's reply checks the frame's raw ``type``
against what a display may send BEFORE decoding, and bounds the JSON nesting, so
a hostile peer can neither make luxd decode a scene's elements nor kill a
reader with a deeply nested frame.
"""

from __future__ import annotations

import socket
import struct
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Self, final

import pytest

from punt_lux.hub.connection_closed import ConnectionClosedError
from punt_lux.hub.display_link import DisplayLink
from punt_lux.hub.display_not_connected import DisplayNotConnectedError
from punt_lux.service.display_paths import DisplayPaths, SocketLiveness
from punt_lux.wire.model import (
    HEADER_FORMAT,
    FrameReader,
    ReadyMessage,
    decode_frame,
    encode_frame,
    recv_message,
    send_message,
)
from punt_lux.wire.model.json_payload import MAX_NESTING, JsonPayload
from punt_lux.wire.model.messages.scene_codec import SceneCodec
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY
from punt_lux.wire.model.scene_presentation import ScenePresentation
from tests.link_access import writer_of

if TYPE_CHECKING:
    from collections.abc import Iterator


def _scene_frame() -> bytes:
    # A well-formed scene, so a decode that was reached would succeed: the
    # refusal under test is the frame's type, checked before any decode.
    return encode_frame(
        {
            "type": "scene",
            "id": "s",
            "frame_id": "f",
            "elements": [{"kind": "text", "id": "t", "content": "x"}],
        }
    )


def _bomb_frame(depth: int = 100_000) -> bytes:
    payload = b"[" * depth + b"]" * depth
    return struct.pack(HEADER_FORMAT, len(payload)) + payload


@pytest.fixture
def decoded(monkeypatch: pytest.MonkeyPatch) -> list[object]:
    """Record every scene decode; the hostile paths must make none."""
    calls: list[object] = []

    def spy(raw: object) -> None:
        calls.append(raw)

    monkeypatch.setattr(SceneCodec, "decode", staticmethod(spy))
    return calls


@final
class _HostileDisplay:
    """A display at a socket path: optionally greets, then answers with ``reply``."""

    _reply: bytes
    _greets: bool
    _server: socket.socket
    _thread: threading.Thread
    path: Path

    def __new__(cls, reply: bytes, *, greets: bool) -> Self:
        self = super().__new__(cls)
        self._reply = reply
        self._greets = greets
        self.path = Path(tempfile.mkdtemp(prefix="lux-")) / "d.sock"
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(str(self.path))
        self._server.listen(1)
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self

    def _serve(self) -> None:
        conn, _ = self._server.accept()
        with conn:
            if self._greets:
                send_message(conn, ReadyMessage())
                self._await_frames(conn, 1)  # the request
            conn.sendall(self._reply)
            self._thread_wait(conn)

    @staticmethod
    def _await_frames(conn: socket.socket, count: int) -> None:
        reader = FrameReader()
        seen = 0
        conn.settimeout(3.0)
        while seen < count:
            reader.feed(conn.recv(65536))
            seen += len(reader.drain())

    @staticmethod
    def _thread_wait(conn: socket.socket) -> None:
        conn.settimeout(3.0)
        try:
            conn.recv(1)
        except (TimeoutError, OSError):
            return

    def stop(self) -> None:
        self._server.close()
        self._thread.join(timeout=5)


@pytest.fixture
def hostile() -> Iterator[Callable[[bytes, bool], _HostileDisplay]]:
    made: list[_HostileDisplay] = []

    def make(reply: bytes, greets: bool) -> _HostileDisplay:
        display = _HostileDisplay(reply, greets=greets)
        made.append(display)
        return display

    yield make
    for display in made:
        display.stop()


if TYPE_CHECKING:
    from collections.abc import Callable


class TestScenesFromADisplay:
    def test_recv_message_refuses_a_scene_before_decoding(
        self, decoded: list[object]
    ) -> None:
        ours, theirs = socket.socketpair()
        with ours, theirs:
            theirs.sendall(_scene_frame())
            with pytest.raises(ValueError, match="not accepted"):
                recv_message(ours, DISPLAY_VOCABULARY, timeout=2.0)
        assert decoded == []

    def test_the_handshake_refuses_a_scene_in_place_of_ready(
        self,
        hostile: Callable[[bytes, bool], _HostileDisplay],
        decoded: list[object],
    ) -> None:
        display = hostile(_scene_frame(), False)
        # The scene arrives where the ReadyMessage should: send it on accept.
        link = DisplayLink.to_socket(
            display.path, auto_spawn=False, connect_timeout=2.0
        )

        with pytest.raises(
            DisplayNotConnectedError, match="malformed Ready"
        ) as refused:
            link.connect()

        # The diagnosis survives the conversion: the wire's own reason is the cause.
        assert isinstance(refused.value.__cause__, ValueError)
        assert "not accepted on this stream" in str(refused.value)
        assert decoded == []

    def test_an_inline_ping_refuses_a_scene_reply(
        self,
        hostile: Callable[[bytes, bool], _HostileDisplay],
        decoded: list[object],
    ) -> None:
        display = hostile(_scene_frame(), True)
        with DisplayLink.to_socket(
            display.path, auto_spawn=False, connect_timeout=2.0
        ) as link:
            link.connect()
            with pytest.raises(ConnectionClosedError) as refused:
                link.desk.asks().ping(timeout=2.0)
            assert "not accepted" in str(refused.value.__cause__)
            assert not link.is_connected
        assert decoded == []

    def test_an_inline_ack_wait_refuses_a_scene_reply(
        self,
        hostile: Callable[[bytes, bool], _HostileDisplay],
        decoded: list[object],
    ) -> None:
        display = hostile(_scene_frame(), True)
        with DisplayLink.to_socket(
            display.path, auto_spawn=False, connect_timeout=2.0
        ) as link:
            link.connect()
            scene = ScenePresentation(frame_id="s").message("s", [])

            def scene_then_ping() -> None:
                writer_of(link).send_scene(scene)
                link.desk.asks().ping(timeout=2.0)

            with pytest.raises(ConnectionClosedError) as refused:
                scene_then_ping()
            assert "not accepted" in str(refused.value.__cause__)
            assert not link.is_connected
        assert decoded == []

    def test_the_liveness_probe_never_decodes_a_squatters_scene(
        self,
        hostile: Callable[[bytes, bool], _HostileDisplay],
        decoded: list[object],
    ) -> None:
        display = hostile(_scene_frame(), False)

        assert DisplayPaths(display.path)._probe() is SocketLiveness.ACCEPTING
        assert decoded == []


class TestDeepFrames:
    def test_a_frame_nested_past_the_bound_is_a_value_error(self) -> None:
        reader = FrameReader()
        reader.feed(_bomb_frame())

        with pytest.raises(ValueError, match="nests"):
            list(reader.iter_typed(DISPLAY_VOCABULARY))

    def test_decode_frame_refuses_a_deep_frame(self) -> None:
        with pytest.raises(ValueError, match="nests"):
            decode_frame(_bomb_frame())

    @pytest.mark.skipif(
        sys.platform == "darwin",
        reason="the bomb frame exceeds the macOS socketpair send buffer, so "
        "sendall blocks forever with no reader; Linux's buffer takes it; see PL-1105",
    )
    def test_recv_message_refuses_a_deep_frame(self) -> None:
        ours, theirs = socket.socketpair()
        with ours, theirs:
            theirs.sendall(_bomb_frame())
            with pytest.raises(ValueError, match="nests"):
                recv_message(ours, DISPLAY_VOCABULARY, timeout=2.0)

    def test_nesting_at_the_bound_is_decoded(self) -> None:
        depth = MAX_NESTING - 1
        payload = b'{"k": ' + b"[" * depth + b"]" * depth + b"}"

        assert JsonPayload(payload).as_object() == {"k": _nest(depth)}

    def test_brackets_inside_strings_do_not_count(self) -> None:
        payload = b'{"text": "' + b"[" * 500 + b'"}'

        assert JsonPayload(payload).as_object() == {"text": "[" * 500}

    def test_an_escaped_quote_does_not_end_a_string(self) -> None:
        payload = b'{"text": "\\"' + b"[" * 500 + b'\\""}'

        assert JsonPayload(payload).as_object() == {"text": '"' + "[" * 500 + '"'}

    def test_an_escaped_backslash_before_the_closing_quote_ends_the_string(
        self,
    ) -> None:
        deep = b"[" * MAX_NESTING + b"]" * MAX_NESTING
        payload = b'{"text": "\\\\", "k": ' + deep + b"}"

        with pytest.raises(ValueError, match="nests deeper"):
            JsonPayload(payload).as_object()

    @pytest.mark.parametrize(
        "unit",
        [b'"', b'\\"', b'"\\', b'{"', b'"[{'],
        ids=["quotes", "escaped-quotes", "quote-backslash", "object-quote", "mixed"],
    )
    def test_unterminated_strings_cost_linear_work(self, unit: bytes) -> None:
        # A quote-matching regex retried from every quote is quadratic in the
        # payload: this size would not finish. The regex holds the GIL while it
        # runs, so no in-process timeout can fire; a child process under a hard
        # deadline turns a regression into a failure instead of a hang.
        script = (
            "import sys\n"
            "from punt_lux.wire.model.json_payload import JsonPayload\n"
            f"unit = {unit!r}\n"
            'payload = b\'{"k": "\' + unit * (4 * 1024 * 1024 // len(unit))\n'
            "try:\n"
            "    JsonPayload(payload).as_object()\n"
            "except ValueError:\n"
            "    sys.exit(0)\n"
            "sys.exit(1)\n"
        )

        try:
            done = subprocess.run(
                [sys.executable, "-I", "-c", script], timeout=_LINEAR_DEADLINE
            )
        except subprocess.TimeoutExpired:
            pytest.fail(
                f"decoding an unterminated string took over {_LINEAR_DEADLINE}s"
            )

        assert done.returncode == 0

    def test_recursion_error_from_the_decoder_becomes_a_value_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(_raw: bytes) -> object:
            raise RecursionError

        monkeypatch.setattr("punt_lux.wire.model.json_payload.json.loads", boom)

        with pytest.raises(ValueError, match="nests too deeply"):
            JsonPayload(b"{}").as_object()


# Linear decoding of the 4 MiB payload takes a fraction of a second.
_LINEAR_DEADLINE = 30.0


def _nest(depth: int) -> list[object]:
    value: list[object] = []
    for _ in range(depth - 1):
        value = [value]
    return value
