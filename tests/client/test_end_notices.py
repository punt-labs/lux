"""An owner's client runs its end handler for each end the Hub reports (DES-109).

The handler runs before the owner restores anything, the Hub is told only after
the handler returned, and a replayed notice never ends a frame of a later
generation.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping

from punt_lux.client.end_server import EndServer
from punt_lux.client.hub_client import LuxHubClient
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.messages.end_notices import OwedEnd
from punt_lux.wire.model.messages.listen import ReadyFrame
from punt_lux.wire.model.messages.relay_frames import RequestFrame


class _Connection:
    """A websocket: a ready handshake listing owed ends, then these live frames."""

    def __init__(self, owed: tuple[OwedEnd, ...], live: tuple[str, ...] = ()) -> None:
        self._owed = owed
        self._live = list(live)
        self.sent: list[str] = []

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
    held: dict[str, int] | None = None,
    on_connect: bool = False,
    fail: bool = False,
) -> LuxHubClient:
    def on_end(frame_id: str, generation: int) -> None:
        events.append(f"end:{frame_id}:{generation}")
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
    import json

    return [json.loads(text) for text in connection.sent]


def test_owner_end_handler_acts_on_notice_it_holds_no_later_generation_for() -> None:
    events: list[str] = []
    connection = _Connection((OwedEnd(frame_id="terminal", generation=2),))

    _run(_client(events, held={"terminal": 2}), connection)

    assert events == ["end:terminal:2"]


def test_restarted_owner_with_no_generation_acts_on_notice() -> None:
    events: list[str] = []
    connection = _Connection((OwedEnd(frame_id="terminal", generation=7),))

    _run(_client(events), connection)

    assert events == ["end:terminal:7"]


def test_replayed_notice_never_ends_a_later_generation_of_a_reused_frame_id() -> None:
    events: list[str] = []
    connection = _Connection((OwedEnd(frame_id="terminal", generation=1),))

    _run(_client(events, held={"terminal": 2}), connection)

    assert events == []
    assert [a["generation"] for a in _acks(connection)] == [1]


def test_client_acknowledges_after_handler_returns() -> None:
    connection = _Connection((OwedEnd(frame_id="terminal", generation=1),))
    sent_when_handled: list[int] = []

    def on_end(_frame_id: str, _generation: int) -> None:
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
        {"kind": "end_ack", "frame_id": "terminal", "generation": 1}
    ]


def test_a_failing_handler_is_not_acknowledged_so_the_hub_lists_it_again() -> None:
    events: list[str] = []
    connection = _Connection((OwedEnd(frame_id="terminal", generation=1),))

    _run(_client(events, fail=True), connection)

    assert events == ["end:terminal:1"]
    assert connection.sent == []


def test_on_connect_runs_after_every_owed_end_handler() -> None:
    events: list[str] = []
    connection = _Connection(
        (
            OwedEnd(frame_id="one", generation=1),
            OwedEnd(frame_id="two", generation=3),
        )
    )

    _run(_client(events, on_connect=True), connection)

    assert events == ["end:one:1", "end:two:3", "connect"]


def test_owner_does_not_restore_frame_whose_notice_is_unhandled() -> None:
    ended: set[str] = set()
    restored: list[str] = []

    def on_end(frame_id: str, _generation: int) -> None:
        ended.add(frame_id)

    def restore() -> None:
        restored.extend(f for f in ("terminal", "music") if f not in ended)

    client = LuxHubClient(
        "ws://127.0.0.1:0/ws",
        ClientIdentity(kind="app", name="voxd", repo="/w/vox"),
        on_callback=lambda _id: None,
        on_event=lambda _topic, _payload: None,
        ends=EndServer(on_end),
        on_connect=restore,
    )

    _run(client, _Connection((OwedEnd(frame_id="terminal", generation=1),)))

    assert restored == ["music"]


def _end_request(generation: int) -> str:
    return RequestFrame(
        request_id="c1.1",
        service="frame",
        operation="end",
        payload={"frame_id": "board", "generation": generation},
    ).model_dump_json()


class _Answering(_Connection):
    """Keeps the stream open until the relayed request has been answered."""

    async def __anext__(self) -> str:
        if self._live:
            return self._live.pop(0)
        for _ in range(100):
            if self.sent:
                break
            await asyncio.sleep(0)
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

    _run(_client(events, held={"board": 2}), connection)

    assert events == []
    assert _acks(connection)[0]["kind"] == "reply"
