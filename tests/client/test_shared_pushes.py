"""An owner that builds a client per scene keeps the scenes earlier ones buffered."""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING

from punt_lux.client._rest_transport import _RestTransport
from punt_lux.client.end_server import EndServer
from punt_lux.client.hub_client import LuxHubClient
from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_transport import HttpResponse
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.operations import RenderRequest

if TYPE_CHECKING:
    import pytest

_IDENTITY = ClientIdentity(kind="app", name="voxd", repo="/w/vox")


def _shown() -> HttpResponse:
    generation = {"boot": "b", "serial": 1}
    body = {"kind": "ok", "scene_id": "s1", "frame_generation": generation}
    return HttpResponse(status=200, body=json.dumps(body).encode())


def _busy() -> HttpResponse:
    body = {"detail": "busy", "code": "rejected", "retryable": True}
    return HttpResponse(status=409, body=json.dumps(body).encode())


class _Hub:
    """Answer each REST call with the next reply and keep the scene ids sent."""

    def __init__(self, *replies: HttpResponse) -> None:
        self._replies = list(replies)
        self.sent: list[str] = []

    def request(self, call: HttpCall) -> HttpResponse:
        self.sent.append(call.path.rsplit("/", 1)[-1])
        return self._replies.pop(0)


def _scene(scene_id: str) -> RenderRequest:
    request = RenderRequest.parse(
        {
            "scene_id": scene_id,
            "elements": [{"kind": "text", "id": "t", "content": "x"}],
            "frame": {"frame_id": scene_id},
        }
    )
    assert isinstance(request, RenderRequest)
    return request


def test_a_later_client_does_not_drop_an_earlier_clients_buffered_scene() -> None:
    ends = EndServer(lambda _frame_id, _generation: None)
    hub = _Hub(_shown(), _busy(), _shown(), _shown())
    first = _RestTransport(hub, _IDENTITY, ends)
    first.render(_scene("s1"))
    first.render(_scene("s1"))

    _RestTransport(hub, _IDENTITY, ends).render(_scene("other"))
    asyncio.run(ends.settled(()))

    assert hub.sent == ["s1", "s1", "other", "s1"]


def _no_leg(*_args: object, **_kwargs: object) -> None:
    """Stand in for the listen leg, which needs a running Hub."""


def test_a_scene_buffered_before_the_listener_took_the_ends_is_replayed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(LuxHubClient, "connect", _no_leg)
    ends = EndServer(lambda _frame_id, _generation: None)
    hub = _Hub(_shown(), _busy(), _shown())
    early = _RestTransport(hub, _IDENTITY, ends)
    early.render(_scene("s1"))
    early.render(_scene("s1"))

    late = _RestTransport(hub, _IDENTITY)
    late.listener(on_callback=lambda _c: None, on_event=lambda _t, _p: None, ends=ends)
    asyncio.run(ends.settled(()))

    assert hub.sent == ["s1", "s1", "s1"]
