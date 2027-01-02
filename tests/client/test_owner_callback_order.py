"""A menu click follows the start of an earlier close on the same listener."""

from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

import pytest

from punt_lux.client._rest_transport import _RestTransport
from punt_lux.client.end_server import EndServer
from punt_lux.client.hub_client import LuxHubClient, _MenuCallbacks
from punt_lux.client.rest_transport import HttpResponse
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.messages.listen import CallbackFrame, ReadyFrame, RenewFrame
from punt_lux.wire.model.messages.relay_frames import ReplyFrame, RequestFrame
from punt_lux.wire.operations import RenderRequest, SceneShown

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from punt_lux.client.rest_http_call import HttpCall
    from punt_lux.wire.model.frame_generation import FrameGeneration


class _Show:
    def request(self, call: HttpCall) -> HttpResponse:
        assert call.path == "/scenes/music"
        return HttpResponse(
            status=200,
            body=b'{"kind":"ok","scene_id":"music",'
            b'"frame_generation":{"boot":"b","serial":1}}',
        )


class _Stream:
    def __init__(self) -> None:
        self.received = asyncio.Event()
        self.disconnect = asyncio.Event()
        self.replied = asyncio.Event()
        self.renewed = asyncio.Event()

    async def recv(self) -> str:
        return ReadyFrame(connection_id="owner").model_dump_json()

    async def send(self, text: str) -> None:
        if text == RenewFrame().model_dump_json():
            self.renewed.set()
            return
        assert ReplyFrame.model_validate_json(text).request_id == "close"
        self.replied.set()

    async def __aiter__(self) -> AsyncIterator[str]:
        yield RequestFrame(
            request_id="close",
            service="frame",
            operation="end",
            payload={"frame_id": "music", "generation": {"boot": "b", "serial": 1}},
        ).model_dump_json()
        yield CallbackFrame(callback_id="click").model_dump_json()
        yield CallbackFrame(callback_id="other").model_dump_json()
        self.received.set()
        await self.disconnect.wait()


@pytest.mark.parametrize("disconnect", [False, True])
def test_close_before_click(
    monkeypatch: pytest.MonkeyPatch, disconnect: bool, caplog: pytest.LogCaptureFixture
) -> None:
    asyncio.run(asyncio.wait_for(_exercise(monkeypatch, disconnect), 10))
    if disconnect:
        assert "cancelled 1 deferred menu callback" in caplog.text


def test_second_click_cannot_pass_a_deferred_click() -> None:
    async def deliver() -> None:
        order: list[str] = []
        ends = EndServer(None)
        ends.note_entry("first", "music")
        ends.note_entry("second", "music")
        menu = _MenuCallbacks(ends, order.append)
        started = asyncio.get_running_loop().create_future()
        menu._starting[started] = "music"
        await menu.dispatch(CallbackFrame(callback_id="first"))
        started.set_result(None)
        await menu.dispatch(CallbackFrame(callback_id="second"))
        await asyncio.gather(*menu._waiting)
        assert order == ["first", "second"]

    asyncio.run(deliver())


def test_busy_worker_cannot_run_stop_after_play() -> None:
    async def deliver() -> None:
        loop = asyncio.get_running_loop()
        loop.set_default_executor(ThreadPoolExecutor(max_workers=1))
        release = threading.Event()
        busy = loop.run_in_executor(None, release.wait, 5)
        order: list[str] = []
        ends = EndServer(lambda _frame, _generation: order.append("stop"))
        stream = _Stream()
        ends.bind(stream)
        ends.note_entry("play", "music")
        menu = _MenuCallbacks(ends, order.append)
        menu.close(
            RequestFrame(
                request_id="close",
                service="frame",
                operation="end",
                payload={"frame_id": "music", "generation": {"boot": "b", "serial": 1}},
            )
        )
        try:
            await asyncio.sleep(0)
            await menu.dispatch(CallbackFrame(callback_id="play"))
        finally:
            release.set()
        await busy
        await stream.replied.wait()
        await asyncio.gather(*menu._waiting)
        assert order == ["stop", "play"]

    asyncio.run(asyncio.wait_for(deliver(), 10))


async def _exercise(monkeypatch: pytest.MonkeyPatch, disconnect: bool) -> None:
    loop = asyncio.get_running_loop()
    waiting = asyncio.Event()
    release = threading.Event()
    original = EndServer.note_shown

    def hold(server: EndServer, request: object, result: object) -> None:
        loop.call_soon_threadsafe(waiting.set)
        assert release.wait(10)
        original(server, request, result)

    monkeypatch.setattr(EndServer, "note_shown", hold)
    order: list[str] = []
    clicked = asyncio.Event()
    started = asyncio.Event()
    finish = asyncio.Event()
    other = asyncio.Event()

    async def end(_frame: str, _generation: FrameGeneration) -> None:
        order.append("close")
        started.set()
        await finish.wait()

    async def click(key: str) -> None:
        if key == "other":
            other.set()
            return
        order.append(key)
        clicked.set()

    identity = ClientIdentity(kind="app", name="player")
    ends = EndServer(end)
    ends.note_entry("click", "music")
    ends.note_entry("other", "panel")
    client = _RestTransport(_Show(), identity, ends)
    listener = LuxHubClient(
        "ws://localhost",
        identity,
        on_callback=click,
        on_event=lambda _topic, _payload: None,
        ends=ends,
        renew_interval=0,
    )
    stream = _Stream()
    request = RenderRequest(scene_id="music", elements=[])
    show = asyncio.create_task(asyncio.to_thread(client.render, request))
    try:
        await waiting.wait()
        session = asyncio.create_task(listener._run_session(stream))  # type: ignore[arg-type]  # structural fake
        await stream.received.wait()
        assert other.is_set()
        await stream.renewed.wait()
        independent: list[str] = []
        second = LuxHubClient(
            "ws://localhost",
            identity,
            on_callback=independent.append,
            on_event=lambda _topic, _payload: None,
            ends=ends,
        )
        await second._dispatch(CallbackFrame(callback_id="click").model_dump_json())
        assert independent == ["click"]
        if disconnect:
            stream.disconnect.set()
            await session
            ends.bind(_Stream())
    finally:
        release.set()
    assert isinstance(await show, SceneShown)
    if disconnect:
        await ends.settled(())
        assert order == []
        return
    await started.wait()
    await clicked.wait()
    assert order == ["close", "click"]
    assert not stream.replied.is_set()
    finish.set()
    await stream.replied.wait()
    stream.disconnect.set()
    await session
