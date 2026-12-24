"""The persistent hub client's frame handling — dispatch, handshake, subscribe.

These exercise :class:`LuxHubClient` without a socket: the dispatch and handshake
logic are pure given a raw frame, so they run under ``asyncio.run`` against
hand-built frames. The live end-to-end loop against a real luxd is covered by the
WebSocket end-to-end test.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
import websockets

from punt_lux.client.end_server import EndServer
from punt_lux.client.hub_client import LuxHubClient
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.messages.listen import (
    CallbackFrame,
    EventFrame,
    ReadyFrame,
    SubscribeFrame,
)
from punt_lux.wire.model.messages.relay_frames import (
    RefusalFrame,
    ReplyFrame,
    RequestFrame,
)


def _identity() -> ClientIdentity:
    return ClientIdentity(kind="app", name="voxd", repo="/w/vox")


def _noop_callback(_callback_id: str) -> None:
    return None


def _noop_event(_topic: str, _payload: Mapping[str, object]) -> None:
    return None


def _client(
    *,
    on_callback: object = _noop_callback,
    on_event: object = _noop_event,
) -> LuxHubClient:
    return LuxHubClient(
        "ws://127.0.0.1:0/ws",
        _identity(),
        on_callback=on_callback,  # type: ignore[arg-type]  # handler protocol; test doubles satisfy it
        on_event=on_event,  # type: ignore[arg-type]
    )


def _reresolve_client(url: str = "ws://127.0.0.1:0/ws") -> LuxHubClient:
    """A client whose reconnect loop re-reads the port file (the daemon path)."""
    return LuxHubClient(
        url,
        _identity(),
        on_callback=_noop_callback,
        on_event=_noop_event,
        reresolve=True,
    )


def _reads_port(value: int | None) -> Callable[[HubPaths], int | None]:
    """A ``HubPaths.read_port`` stand-in returning a fixed port (or ``None``)."""

    def _read(_self: HubPaths) -> int | None:
        return value

    return _read


class _FakeConnection:
    """A stand-in websocket: a ready handshake, then an immediately-ended stream.

    ``recv`` returns the handshake frame and async-iteration stops at once, so a
    session runs its handshake and ``on_connect`` and returns, which drives the
    listen loop's reconnect. Reused across connects — it holds no per-session state.
    """

    async def __aenter__(self) -> _FakeConnection:
        return self

    async def __aexit__(self, *_exc: object) -> bool:
        return False

    async def recv(self) -> str:
        return ReadyFrame(connection_id="c").model_dump_json()

    async def send(self, _frame: str) -> None:
        return None

    def __aiter__(self) -> _FakeConnection:
        return self

    async def __anext__(self) -> str:
        raise StopAsyncIteration


def _client_with_on_connect(on_connect: Callable[[], None]) -> LuxHubClient:
    """A pinned client (no port file) carrying an ``on_connect`` callback."""
    return LuxHubClient(
        "ws://127.0.0.1:0/ws",
        _identity(),
        on_callback=_noop_callback,
        on_event=_noop_event,
        on_connect=on_connect,
    )


def test_a_callback_frame_dispatches_to_the_callback_handler() -> None:
    seen: list[str] = []
    client = _client(on_callback=seen.append)
    asyncio.run(client._dispatch(CallbackFrame(callback_id="notes").model_dump_json()))
    assert seen == ["notes"]


def test_an_event_frame_dispatches_topic_and_payload() -> None:
    seen: list[tuple[str, Mapping[str, object]]] = []

    def record(topic: str, payload: Mapping[str, object]) -> None:
        seen.append((topic, payload))

    client = _client(on_event=record)
    client.subscribe("music.play")
    frame = EventFrame(topic="music.play", payload={"album_id": "jazz-1"})
    asyncio.run(client._dispatch(frame.model_dump_json()))
    assert seen == [("music.play", {"album_id": "jazz-1"})]


def test_an_async_handler_is_awaited() -> None:
    seen: list[str] = []

    async def handler(callback_id: str) -> None:
        seen.append(callback_id)

    client = _client(on_callback=handler)
    asyncio.run(client._dispatch(CallbackFrame(callback_id="notes").model_dump_json()))
    assert seen == ["notes"]


def test_the_handshake_frame_yields_the_connection_id() -> None:
    client = _client()
    conn = client._ready(ReadyFrame(connection_id="abc123").model_dump_json())
    assert conn == "abc123"


def test_a_non_ready_first_frame_is_a_protocol_error() -> None:
    client = _client()
    with pytest.raises(ValueError, match="ready handshake"):
        client._ready(CallbackFrame(callback_id="notes").model_dump_json())


def test_end_retry_survives_a_prolonged_outage() -> None:
    ends = EndServer(None)
    assert ends.retry_delay() == 0.2
    assert ends.retry_delay() == 0.4
    for _ in range(2048):
        assert ends.retry_delay() <= 5.0
    assert ends.retry_delay() == 5.0
    asyncio.run(ends.settled(()))
    assert ends.retry_delay() == 0.2


def test_subscribe_accumulates_topics_for_the_next_connect() -> None:
    client = _client()
    client.subscribe("music.play", "music.stop")
    client.subscribe("music.play")  # a repeat is folded, not duplicated
    assert client.desired_topics == {"music.play", "music.stop"}


def test_offline_app_choices_survive_restart_and_are_identity_scoped(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))

    def local(repo: str = "/w/vox") -> LuxHubClient:
        return LuxHubClient.connect(
            ClientIdentity(kind="app", name="voxd", repo=repo),
            on_callback=_noop_callback,
            on_event=_noop_event,
        )

    first = local()
    first.subscribe("play", "stop")
    assert not first.connection_id
    assert local().desired_topics == {"play", "stop"}
    assert not local("/other").desired_topics
    assert not _client().desired_topics
    local().unsubscribe("play")
    first.subscribe("new")
    assert local().desired_topics == {"stop", "new"}
    local().unsubscribe("stop", "new")
    assert not local().desired_topics


def test_live_subscription_changes_are_sent_without_reconnecting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client()
    sent: list[SubscribeFrame] = []

    class Changing(_FakeConnection):
        async def send(self, frame: str) -> None:
            if '"subscribe"' in frame:
                sent.append(SubscribeFrame.model_validate_json(frame))

        async def __anext__(self) -> str:
            client.unsubscribe("play")
            client.subscribe("stop")
            for _ in range(10):
                await asyncio.sleep(0)
            raise StopAsyncIteration

    def connect(*args: object, **kwargs: object) -> Changing:
        client.stop()
        return Changing()

    client.subscribe("play")
    monkeypatch.setattr(websockets, "connect", connect)
    asyncio.run(client.listen())
    assert [frame.topics for frame in sent] == [("play",), ("stop",)]
    assert sent[-1].remove == ("play",)


def test_no_queued_event_after_unsubscribe(monkeypatch: pytest.MonkeyPatch) -> None:
    received: list[str] = []

    def record(topic: str, _payload: Mapping[str, object]) -> None:
        received.append(topic)

    client = _client(on_event=record)
    client.subscribe("play")

    class Queued(_FakeConnection):
        async def __anext__(self) -> str:
            if not client.desired_topics:
                raise StopAsyncIteration
            client.unsubscribe("play")
            return EventFrame(topic="play", payload={}).model_dump_json()

    def connect(*args: object, **kwargs: object) -> Queued:
        client.stop()
        return Queued()

    monkeypatch.setattr(websockets, "connect", connect)
    asyncio.run(client.listen())
    assert received == []


def test_subscription_send_failure_releases_socket_for_reconnect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client()
    closed = asyncio.Event()

    class Broken(_FakeConnection):
        async def send(self, frame: str) -> None:
            raise OSError("socket lost")

        async def close(self) -> None:
            closed.set()

        async def __anext__(self) -> str:
            client.subscribe("play")
            for _ in range(10):
                await asyncio.sleep(0)
            raise StopAsyncIteration

    def connect(*args: object, **kwargs: object) -> Broken:
        client.stop()
        return Broken()

    monkeypatch.setattr(websockets, "connect", connect)
    asyncio.run(client.listen())
    assert closed.is_set()
    assert client.desired_topics == {"play"}


def test_a_mid_stream_ready_frame_is_inert() -> None:
    # Only the handshake carries ready; a stray one mid-stream dispatches to nothing.
    calls: list[object] = []

    def record_event(topic: str, payload: Mapping[str, object]) -> None:
        calls.append((topic, payload))

    client = _client(on_callback=calls.append, on_event=record_event)
    asyncio.run(client._dispatch(ReadyFrame(connection_id="x").model_dump_json()))
    assert calls == []


def test_the_client_declares_its_identity_in_the_handshake_headers() -> None:
    # The headers the client sends are exactly REST's, so the two legs share a
    # connection: a callback registered over REST is delivered on this stream.
    client = _client()
    assert client._headers == ClientHeaders.to_wire(_identity())


def test_a_subscribe_frame_round_trips_through_the_wire() -> None:
    frame = SubscribeFrame(topics=("music.play", "music.stop"))
    assert (
        frame.model_dump_json()
        == '{"kind":"subscribe","topics":["music.play","music.stop"]}'
    )
    assert SubscribeFrame.model_validate_json(frame.model_dump_json()) == frame
    removal = SubscribeFrame(topics=(), remove=("music.play",))
    assert removal.model_dump_json() == (
        '{"kind":"subscribe","topics":[],"remove":["music.play"]}'
    )
    assert SubscribeFrame.model_validate_json(removal.model_dump_json()) == removal


def test_short_lived_connections_back_off_and_clear_live_identity(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    delays: list[float] = []
    attempts = 0
    client = _client()

    def connect(*args: object, **kwargs: object) -> _FakeConnection:
        nonlocal attempts
        attempts += 1
        if attempts == 9:
            client.stop()
        if attempts % 2 == 0:
            raise OSError("private endpoint")
        return _FakeConnection()

    async def pause(self: LuxHubClient, seconds: float) -> None:
        delays.append(seconds)
        assert not self.connection_id

    monkeypatch.setattr(websockets, "connect", connect)
    monkeypatch.setattr(LuxHubClient, "_backoff", pause)
    asyncio.run(client.listen())
    assert delays == [0.1, 0.2, 0.4, 0.8, 1.6, 3.2, 5, 5]
    assert not client.connection_id
    assert "retry" in caplog.text
    assert "private endpoint" not in caplog.text


def test_on_connect_fires_after_the_first_connect_and_again_after_a_reconnect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The register-fresh callback runs after every handshake, not just the first:
    # the internal reconnect restores subscriptions but not lease-expired callbacks,
    # so an app re-registers here. Each fake session ends at once, driving a clean
    # reconnect; on_connect stops the loop after the second so the test terminates.
    ids: list[str] = []

    def on_connect() -> None:
        ids.append(client.connection_id)  # set by the handshake before this runs
        if len(ids) >= 2:
            client.stop()

    client = _client_with_on_connect(on_connect)

    def _connect(*_a: object, **_k: object) -> _FakeConnection:
        return _FakeConnection()

    monkeypatch.setattr(websockets, "connect", _connect)

    asyncio.run(client.listen())

    # Fired once per handshake, and each ran after the connection id was bound.
    assert ids == ["c", "c"]


def test_a_raising_on_connect_is_isolated_and_the_listen_loop_survives(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A failed register-fresh must not tear down a healthy connection: the callout
    # is logged and the session proceeds. The loop ends only because the fake
    # connection stops it, and listen() returns rather than propagating the error.
    calls: list[int] = []

    def on_connect() -> None:
        calls.append(1)
        raise RuntimeError("register-fresh failed")

    client = _client_with_on_connect(on_connect)

    def _connect(*_a: object, **_k: object) -> _FakeConnection:
        client.stop()  # end after this one session so the loop terminates
        return _FakeConnection()

    monkeypatch.setattr(websockets, "connect", _connect)

    # listen() must not raise — the RuntimeError was isolated, not propagated.
    asyncio.run(client.listen())
    assert calls == [1]


def test_a_reconnect_re_resolves_a_changed_port_file_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A luxd restart onto a new port must be followed, not backed off against
    # forever: each reconnect re-reads the port file and rebuilds the url.
    client = _reresolve_client()
    monkeypatch.setattr(HubPaths, "read_port", _reads_port(9001))
    assert client._current_url() == "ws://127.0.0.1:9001/ws"
    monkeypatch.setattr(HubPaths, "read_port", _reads_port(9002))
    assert client._current_url() == "ws://127.0.0.1:9002/ws"


def test_a_missing_port_file_yields_no_url_and_keeps_the_last_known(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _reresolve_client()
    monkeypatch.setattr(HubPaths, "read_port", _reads_port(9001))
    assert client._current_url() == "ws://127.0.0.1:9001/ws"
    # luxd goes down mid-restart: the port file is gone. No url to connect to,
    # but the last-known url is preserved so nothing is lost.
    monkeypatch.setattr(HubPaths, "read_port", _reads_port(None))
    assert client._current_url() is None
    assert client._url == "ws://127.0.0.1:9001/ws"


def test_a_pinned_client_never_re_resolves_from_the_port_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A client built with an explicit url (a test, a direct endpoint) keeps it
    # across reconnects and never consults the port file.
    client = _client()  # reresolve defaults to False
    monkeypatch.setattr(HubPaths, "read_port", _reads_port(9999))
    assert client._current_url() == "ws://127.0.0.1:0/ws"


def test_the_loop_backs_off_while_the_port_is_absent_then_connects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The reconnect loop stays alive across a missing port file and connects the
    # moment a port reappears — a restarting luxd is rejoined, not abandoned.
    client = _reresolve_client()
    reads = {"n": 0}

    def _read_port(_self: HubPaths) -> int | None:
        reads["n"] += 1
        return None if reads["n"] <= 2 else 9100  # absent twice, then a port

    connected: list[str] = []

    def _connect(url: str, **_kwargs: object) -> object:
        connected.append(url)
        client.stop()  # one attempt is enough to prove the loop reached connect
        raise OSError("no server")

    async def _no_delay(_seconds: float) -> None:
        return None

    monkeypatch.setattr(HubPaths, "read_port", _read_port)
    monkeypatch.setattr(websockets, "connect", _connect)
    monkeypatch.setattr(asyncio, "sleep", _no_delay)

    asyncio.run(client.listen())

    # Two absent reads were tolerated (loop kept going), then the reappeared port
    # was used for the one connect attempt.
    assert connected == ["ws://127.0.0.1:9100/ws"]
    assert reads["n"] == 3


class _RequestingConnection:
    """A websocket that delivers one request frame, then ends; it records sends."""

    def __init__(self, frame: str) -> None:
        self._frames = [frame]
        self.sent: list[str] = []

    async def recv(self) -> str:
        return ReadyFrame(connection_id="c").model_dump_json()

    async def send(self, text: str) -> None:
        self.sent.append(text)

    def __aiter__(self) -> _RequestingConnection:
        return self

    async def __anext__(self) -> str:
        if self._frames:
            return self._frames.pop(0)
        # Keep the stream open until the request has been answered; a stream
        # that ends first cancels the request in flight, as a real disconnect does.
        for _ in range(2000):
            if self.sent:
                break
            await asyncio.sleep(0.001)
        raise StopAsyncIteration


def _requesting_client(on_request: object | None) -> LuxHubClient:
    return LuxHubClient(
        "ws://127.0.0.1:0/ws",
        _identity(),
        on_callback=_noop_callback,
        on_event=_noop_event,
        on_request=on_request,  # type: ignore[arg-type]  # handler protocol; test doubles satisfy it
    )


def _run_one_request(client: LuxHubClient) -> _RequestingConnection:
    frame = RequestFrame(
        request_id="c1.1", service="terminal", operation="ls", payload={}
    ).model_dump_json()
    connection = _RequestingConnection(frame)

    async def scenario() -> None:
        await client._run_session(connection)  # type: ignore[arg-type]  # structural fake
        await asyncio.sleep(0)

    asyncio.run(scenario())
    return connection


def test_a_request_frame_is_answered_by_the_on_request_handler() -> None:
    def handler(
        service: str, operation: str, _payload: Mapping[str, object]
    ) -> Mapping[str, object]:
        return {"served": f"{service}.{operation}"}

    connection = _run_one_request(_requesting_client(handler))

    assert [ReplyFrame.model_validate_json(t) for t in connection.sent] == [
        ReplyFrame(request_id="c1.1", payload={"served": "terminal.ls"})
    ]


def test_a_request_to_a_client_with_no_handler_is_refused_not_dropped() -> None:
    connection = _run_one_request(_requesting_client(None))

    assert [RefusalFrame.model_validate_json(t).code for t in connection.sent] == [
        "not_found"
    ]
