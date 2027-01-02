"""Only an outstanding show of the same frame delays an owner's close."""

from __future__ import annotations

import asyncio
import threading
from typing import TYPE_CHECKING

import pytest

from punt_lux.client._rest_transport import _RestTransport
from punt_lux.client.end_server import EndServer
from punt_lux.client.rest_transport import HttpResponse, HubUnavailableError
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.messages.relay_frames import ReplyFrame, RequestFrame
from punt_lux.wire.operations import OpError, RenderRequest, SceneShown
from punt_lux.wire.operations.render import FrameSpec

if TYPE_CHECKING:
    from punt_lux.client.rest_http_call import HttpCall


class _Stalled:
    def __init__(self, outcome: str) -> None:
        self.outcome = outcome
        self.paths: list[str] = []
        self.waiting = asyncio.Event()
        self.loop = asyncio.get_running_loop()
        self.release = threading.Event()

    def request(self, call: HttpCall) -> HttpResponse:
        self.paths.append(call.path)
        if self.outcome != "refused" and len(self.paths) == 1:
            raise HubUnavailableError("lost reply")
        self.loop.call_soon_threadsafe(self.waiting.set)
        assert self.release.wait(10)
        if self.outcome == "unknown":
            raise HubUnavailableError("lost inquiry")
        if self.outcome == "refused":
            return HttpResponse(status=400, body=b'{"code":"rejected","detail":"no"}')
        return HttpResponse(
            status=200,
            body=b'{"kind":"ok","outcome":"applied",'
            b'"frame_generation":{"boot":"b","serial":2}}',
        )


class _Replies:
    def __init__(self) -> None:
        self.ids: asyncio.Queue[str] = asyncio.Queue()

    async def send(self, text: str) -> None:
        self.ids.put_nowait(ReplyFrame.model_validate_json(text).request_id)


def _close(frame: str) -> RequestFrame:
    return RequestFrame(
        request_id=frame,
        service="frame",
        operation="end",
        payload={"frame_id": frame, "generation": {"boot": "b", "serial": 1}},
    )


@pytest.mark.parametrize("outcome", ["refused", "unknown", "applied"])
def test_dispatch_during_a_show(outcome: str) -> None:
    asyncio.run(_exercise(outcome))


async def _exercise(outcome: str) -> None:
    ran: list[str] = []

    async def end(frame: str, _generation: FrameGeneration) -> None:
        ran.append(frame)

    ends = EndServer(end)
    replies = _Replies()
    ends.bind(replies)
    transport = _Stalled(outcome)
    client = _RestTransport(transport, ClientIdentity(kind="app", name="player"), ends)
    request = RenderRequest(
        scene_id="song", frame=FrameSpec(frame_id="music"), elements=[]
    )
    show = asyncio.create_task(asyncio.to_thread(client.render, request))
    try:
        await asyncio.wait_for(transport.waiting.wait(), 10)
        ends.start(_close("music"))
        ends.start(_close("panel"))
        await asyncio.sleep(0)
        assert ran == ["panel"]
        assert replies.ids.get_nowait() == "panel"
    finally:
        transport.release.set()
    if outcome == "unknown":
        with pytest.raises(HubUnavailableError, match="lost inquiry"):
            await show
    elif outcome == "refused":
        assert isinstance(await show, OpError)
    else:
        assert isinstance(await show, SceneShown)
    assert await asyncio.wait_for(replies.ids.get(), 10) == "music"
    assert ran == (["panel"] if outcome == "applied" else ["panel", "music"])
    await ends.settled(())
    assert transport.paths[0] == "/scenes/song"
    assert len(transport.paths) == (1 if outcome == "refused" else 2)
    if outcome != "refused":
        assert transport.paths[1].endswith("/outcome")
