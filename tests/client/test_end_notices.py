"""An owner's client runs its end handler for each end the Hub reports (DES-109).

The handler runs before the owner restores anything, the Hub is told only after
the handler returned, and a replayed notice never ends a frame of a later
generation of the same Hub boot.
"""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Mapping

from punt_lux.client.end_server import EndServer
from punt_lux.client.hub_client import LuxHubClient
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.messages.end_notices import OwedEnd
from punt_lux.wire.model.messages.listen import ReadyFrame
from punt_lux.wire.model.messages.relay_frames import RequestFrame

_BOOT = "boot-a"


def _gen(serial: int, boot: str = _BOOT) -> FrameGeneration:
    return FrameGeneration(boot=boot, serial=serial)


def _owed(frame_id: str, serial: int, boot: str = _BOOT) -> OwedEnd:
    return OwedEnd(frame_id=frame_id, generation=_gen(serial, boot))


class _Connection:
    """A websocket: a ready handshake listing owed ends, then these live frames."""

    def __init__(self, owed: tuple[OwedEnd, ...], live: tuple[str, ...] = ()) -> None:
        self._owed = owed
        self._live = list(live)
        self.sent: list[str] = []
        self.closed = False

    async def close(self) -> None:
        self.closed = True

    async def recv(self) -> str:
        return ReadyFrame(connection_id="c", owed_ends=self._owed).model_dump_json()

    async def send(self, text: str) -> None:
        self.sent.append(text)

    def __aiter__(self) -> _Connection:
        return self

    async def __anext__(self) -> str:
        if self._live:
            return self._live.pop(0)
        raise StopAsyncIteration


def _client(
    events: list[str],
    *,
    held: dict[str, FrameGeneration] | None = None,
    on_connect: bool = False,
    fail: bool = False,
) -> LuxHubClient:
    def on_end(frame_id: str, generation: FrameGeneration) -> None:
        events.append(f"end:{frame_id}:{generation.serial}")
        if fail:
            raise RuntimeError("handler failed")

    def connected() -> None:
        events.append("connect")

    ends = EndServer(on_end)
    for frame_id, generation in (held or {}).items():
        ends.note_generation(frame_id, generation)
    return LuxHubClient(
        "ws://127.0.0.1:0/ws",
        ClientIdentity(kind="app", name="voxd", repo="/w/vox"),
        on_callback=lambda _id: None,
        on_event=lambda _topic, _payload: None,
        ends=ends,
        on_connect=connected if on_connect else None,
    )


def _run(client: LuxHubClient, connection: _Connection) -> None:
    asyncio.run(client._run_session(connection))  # type: ignore[arg-type]  # structural fake


def _acks(connection: _Connection) -> list[Mapping[str, object]]:
    return [json.loads(text) for text in connection.sent]


def test_owner_end_handler_acts_on_notice_it_holds_no_later_generation_for() -> None:
    events: list[str] = []
    connection = _Connection((_owed("terminal", 2),))

    _run(_client(events, held={"terminal": _gen(2)}), connection)

    assert events == ["end:terminal:2"]


def test_restarted_owner_with_no_generation_acts_on_notice() -> None:
    events: list[str] = []
    connection = _Connection((_owed("terminal", 7),))

    _run(_client(events), connection)

    assert events == ["end:terminal:7"]


def test_replayed_notice_never_ends_a_later_generation_of_a_reused_frame_id() -> None:
    events: list[str] = []
    connection = _Connection((_owed("terminal", 1),))

    _run(_client(events, held={"terminal": _gen(2)}), connection)

    assert events == []
    assert [a["generation"] for a in _acks(connection)] == [
        {"boot": _BOOT, "serial": 1}
    ]


def test_a_notice_from_a_restarted_hub_is_acted_on_though_the_serial_is_lower() -> None:
    events: list[str] = []
    connection = _Connection((_owed("terminal", 1, boot="boot-b"),))

    _run(_client(events, held={"terminal": _gen(5)}), connection)

    assert events == ["end:terminal:1"]


def test_client_acknowledges_after_handler_returns() -> None:
    connection = _Connection((_owed("terminal", 1),))
    sent_when_handled: list[int] = []

    def on_end(_frame_id: str, _generation: FrameGeneration) -> None:
        sent_when_handled.append(len(connection.sent))

    client = LuxHubClient(
        "ws://127.0.0.1:0/ws",
        ClientIdentity(kind="app", name="voxd", repo="/w/vox"),
        on_callback=lambda _id: None,
        on_event=lambda _topic, _payload: None,
        ends=EndServer(on_end),
    )

    _run(client, connection)

    assert sent_when_handled == [0]
    assert _acks(connection) == [
        {
            "kind": "end_ack",
            "frame_id": "terminal",
            "generation": {"boot": _BOOT, "serial": 1},
        }
    ]


def test_a_failing_handler_is_not_acknowledged_so_the_hub_lists_it_again() -> None:
    events: list[str] = []
    connection = _Connection((_owed("terminal", 1),))

    _run(_client(events, fail=True), connection)

    assert events == ["end:terminal:1"]
    assert connection.sent == []
    assert connection.closed


def test_on_connect_runs_after_every_owed_end_handler() -> None:
    events: list[str] = []
    connection = _Connection((_owed("one", 1), _owed("two", 3)))

    _run(_client(events, on_connect=True), connection)

    assert events == ["end:one:1", "end:two:3", "connect"]


def test_owner_does_not_restore_frame_whose_notice_is_unhandled() -> None:
    restored: list[str] = []

    def on_end(_frame_id: str, _generation: FrameGeneration) -> None:
        raise RuntimeError("handler failed")

    client = LuxHubClient(
        "ws://127.0.0.1:0/ws",
        ClientIdentity(kind="app", name="voxd", repo="/w/vox"),
        on_callback=lambda _id: None,
        on_event=lambda _topic, _payload: None,
        ends=EndServer(on_end),
        on_connect=lambda: restored.append("restore"),
    )

    connection = _Connection((_owed("terminal", 1),))

    _run(client, connection)

    assert restored == []
    assert connection.closed


def test_the_other_owed_ends_still_run_when_one_handler_fails() -> None:
    events: list[str] = []

    def on_end(frame_id: str, _generation: FrameGeneration) -> None:
        events.append(frame_id)
        if frame_id == "one":
            raise RuntimeError("handler failed")

    client = LuxHubClient(
        "ws://127.0.0.1:0/ws",
        ClientIdentity(kind="app", name="voxd", repo="/w/vox"),
        on_callback=lambda _id: None,
        on_event=lambda _topic, _payload: None,
        ends=EndServer(on_end),
    )
    connection = _Connection((_owed("one", 1), _owed("two", 1)))

    _run(client, connection)

    assert events == ["one", "two"]
    assert [a["frame_id"] for a in _acks(connection)] == ["two"]


def _end_request(serial: int, boot: str = _BOOT) -> str:
    return RequestFrame(
        request_id="c1.1",
        service="frame",
        operation="end",
        payload={
            "frame_id": "board",
            "generation": {"boot": boot, "serial": serial},
        },
    ).model_dump_json()


class _Answering(_Connection):
    """Keeps the stream open until the relayed request has been answered."""

    async def __anext__(self) -> str:
        if self._live:
            return self._live.pop(0)
        # A plain handler runs in a worker thread, so wait in real time for it.
        for _ in range(2000):
            if self.sent:
                break
            await asyncio.sleep(0.001)
        raise StopAsyncIteration


def test_a_relayed_end_request_runs_the_handler_and_replies() -> None:
    events: list[str] = []
    connection = _Answering((), (_end_request(4),))

    _run(_client(events), connection)

    assert events == ["end:board:4"]
    assert _acks(connection) == [{"kind": "reply", "request_id": "c1.1", "payload": {}}]


def test_a_failing_handler_refuses_the_relayed_request_so_the_content_stays() -> None:
    events: list[str] = []
    connection = _Answering((), (_end_request(4),))

    _run(_client(events, fail=True), connection)

    (answer,) = _acks(connection)
    assert (answer["kind"], answer["code"]) == ("refusal", "fault")


def test_a_relayed_end_for_a_replaced_generation_runs_no_handler() -> None:
    events: list[str] = []
    connection = _Answering((), (_end_request(1),))

    _run(_client(events, held={"board": _gen(2)}), connection)

    assert events == []
    assert _acks(connection)[0]["kind"] == "reply"


def test_a_listener_with_no_end_handler_still_connects_and_acknowledges_nothing() -> (
    None
):
    connected: list[str] = []
    client = LuxHubClient(
        "ws://127.0.0.1:0/ws",
        ClientIdentity(kind="app", name="voxd", repo="/w/vox"),
        on_callback=lambda _id: None,
        on_event=lambda _topic, _payload: None,
        on_connect=lambda: connected.append("connect"),
    )
    connection = _Connection((_owed("terminal", 1),))

    _run(client, connection)

    assert connected == ["connect"]
    assert connection.sent == []
    assert not connection.closed


def test_a_synchronous_end_handler_runs_off_the_event_loop_thread() -> None:
    loop_thread = threading.get_ident()
    ran_on: list[int] = []

    def on_end(_frame_id: str, _generation: FrameGeneration) -> None:
        ran_on.append(threading.get_ident())

    client = LuxHubClient(
        "ws://127.0.0.1:0/ws",
        ClientIdentity(kind="app", name="voxd", repo="/w/vox"),
        on_callback=lambda _id: None,
        on_event=lambda _topic, _payload: None,
        ends=EndServer(on_end),
    )

    _run(client, _Connection((_owed("terminal", 1),)))

    assert len(ran_on) == 1
    assert ran_on[0] != loop_thread


def test_an_async_end_handler_runs_on_the_event_loop() -> None:
    loop_thread = threading.get_ident()
    ran_on: list[int] = []

    async def on_end(_frame_id: str, _generation: FrameGeneration) -> None:
        ran_on.append(threading.get_ident())

    client = LuxHubClient(
        "ws://127.0.0.1:0/ws",
        ClientIdentity(kind="app", name="voxd", repo="/w/vox"),
        on_callback=lambda _id: None,
        on_event=lambda _topic, _payload: None,
        ends=EndServer(on_end),
    )

    _run(client, _Connection((_owed("terminal", 1),)))

    assert ran_on == [loop_thread]
