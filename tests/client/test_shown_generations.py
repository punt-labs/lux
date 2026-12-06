"""A show's reply teaches the owner which generation of its frame is current."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

from punt_lux.client._rest_transport import _RestTransport
from punt_lux.client.end_server import EndServer
from punt_lux.client.facade import LuxClient
from punt_lux.client.rest_transport import HttpResponse
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.operations import (
    RenderDashboardRequest,
    RenderRequest,
    RenderTableRequest,
)
from punt_lux.wire.operations.render import FrameSpec

if TYPE_CHECKING:
    from punt_lux.client.rest_http_call import HttpCall

_BOOT = "boot-a"


class _Replies:
    """Answers each show with the next canned reply, in order."""

    def __init__(self, *replies: HttpResponse) -> None:
        self._replies = list(replies)

    def request(self, call: HttpCall) -> HttpResponse:
        _ = call
        return self._replies.pop(0)


class _Wire:
    """A connection that records what the owner sends."""

    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, text: str) -> None:
        self.sent.append(text)


def _shown(serial: int) -> HttpResponse:
    body = (
        '{"kind":"ok","scene_id":"music","frame_generation":'
        f'{{"boot":"{_BOOT}","serial":{serial}}}}}'
    )
    return HttpResponse(status=200, body=body.encode())


def _failed() -> HttpResponse:
    return HttpResponse(
        status=400, body=b'{"code":"rejected","reason":"no","retryable":false}'
    )


def _owner(
    monkeypatch: pytest.MonkeyPatch, *replies: HttpResponse
) -> tuple[LuxClient, EndServer, list[str]]:
    ended: list[str] = []
    ends = EndServer(lambda frame_id, _generation: ended.append(frame_id))
    ends.bind(_Wire())
    identity = ClientIdentity(kind="app", name="voxd", repo="/w/vox")
    client = LuxClient(_RestTransport(_Replies(*replies), identity), identity)
    monkeypatch.setattr(
        "punt_lux.client._rest_transport.LuxHubClient.connect",
        MagicMock(return_value=MagicMock()),
    )
    client.listener(
        on_callback=lambda _id: None, on_event=lambda _t, _p: None, ends=ends
    )
    return client, ends, ended


def _owner_frame(frame_id: str | None = "music") -> FrameSpec:
    return FrameSpec(frame_id=frame_id, lifetime="owned", end_action="owner")


def _stale(serial: int = 1) -> FrameGeneration:
    return FrameGeneration(boot=_BOOT, serial=serial)


def _render(client: LuxClient, frame: FrameSpec) -> object:
    text = {"kind": "text", "id": "t", "content": "hi"}
    request = RenderRequest.model_validate(
        {"scene_id": "music", "elements": [text], "frame": frame.model_dump()}
    )
    return asyncio.run(client.scene.show(request))


def _table(client: LuxClient, frame: FrameSpec) -> object:
    request = RenderTableRequest(
        scene_id="music", columns=["a"], rows=[["1"]], frame=frame
    )
    return asyncio.run(client.scene.table(request))


def _dashboard(client: LuxClient, frame: FrameSpec) -> object:
    return asyncio.run(
        client.scene.dashboard(RenderDashboardRequest(scene_id="music", frame=frame))
    )


_SHOWS = pytest.mark.parametrize("show", [_render, _table, _dashboard])


@_SHOWS
def test_a_stale_end_is_skipped_after_the_frame_was_replaced(
    show: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, ends, ended = _owner(monkeypatch, _shown(1), _shown(2))
    show(client, _owner_frame())  # type: ignore[operator]  # the three show helpers share one shape
    show(client, _owner_frame())  # type: ignore[operator]

    settled = asyncio.run(ends.handle("music", _stale(1)))

    assert settled
    assert ended == []


def test_the_frame_id_defaults_to_the_scene_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, ends, ended = _owner(monkeypatch, _shown(2))
    _render(client, _owner_frame(frame_id=None))

    asyncio.run(ends.handle("music", _stale(1)))

    assert ended == []


def test_a_failed_show_records_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    client, ends, ended = _owner(monkeypatch, _shown(1), _failed())
    _render(client, _owner_frame())
    _render(client, _owner_frame())  # refused: generation 2 was never shown

    asyncio.run(ends.handle("music", _stale(1)))

    assert ended == ["music"]


def test_an_end_for_the_current_generation_still_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, ends, ended = _owner(monkeypatch, _shown(2))
    _render(client, _owner_frame())

    asyncio.run(ends.handle("music", _stale(2)))

    assert ended == ["music"]


def test_an_owner_frame_needs_an_end_handler_not_just_an_end_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    identity = ClientIdentity(kind="app", name="voxd", repo="/w/vox")
    client = LuxClient(_RestTransport(_Replies(_shown(1)), identity), identity)
    monkeypatch.setattr(
        "punt_lux.client._rest_transport.LuxHubClient.connect",
        MagicMock(return_value=MagicMock()),
    )
    client.listener(
        on_callback=lambda _id: None,
        on_event=lambda _t, _p: None,
        ends=EndServer(None),
    )

    for show in (_render, _table, _dashboard):
        with pytest.raises(ProgrammerError, match="end handler"):
            show(client, _owner_frame())
