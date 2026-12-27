"""An owner's library stamps what it sends and settles a show with no reply."""

from __future__ import annotations

import asyncio
import json

import pytest

from punt_lux.client._rest_transport import _RestTransport
from punt_lux.client.end_server import EndServer
from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_transport import HttpResponse, HubUnavailableError
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.operations import OpError, RenderRequest, SceneShown

_IDENTITY = ClientIdentity(kind="app", name="voxd", repo="/w/vox")
_GEN = FrameGeneration(boot="b", serial=1)


def _shown(scene: str = "s1", serial: int = 1) -> HttpResponse:
    body = {
        "kind": "ok",
        "scene_id": scene,
        "frame_generation": {"boot": "b", "serial": serial},
    }
    return HttpResponse(status=200, body=json.dumps(body).encode())


def _outcome(kind: str) -> HttpResponse:
    body = {"kind": "ok", "outcome": kind}
    return HttpResponse(status=200, body=json.dumps(body).encode())


def _gone() -> HttpResponse:
    body = {"detail": "no content", "code": "not_found", "retryable": False}
    return HttpResponse(status=404, body=json.dumps(body).encode())


class Scripted:
    """Answer each call in turn with the next reply, or raise it; keep the calls."""

    def __init__(self, *replies: HttpResponse | HubUnavailableError) -> None:
        self._replies = list(replies)
        self.calls: list[HttpCall] = []

    def request(self, call: HttpCall) -> HttpResponse:
        self.calls.append(call)
        reply = self._replies.pop(0)
        if isinstance(reply, HubUnavailableError):
            raise reply
        return reply

    def frame_of(self, index: int) -> dict[str, object]:
        body = json.loads(self.calls[index].body or b"{}")
        return dict(body["frame"])


def _owner(transport: Scripted) -> tuple[_RestTransport, EndServer, list[str]]:
    ended: list[str] = []
    ends = EndServer(lambda frame_id, _generation: ended.append(frame_id))
    client = _RestTransport(transport, _IDENTITY, ends)
    return client, ends, ended


def _scene(content: str = "hi") -> RenderRequest:
    request = RenderRequest.parse(
        {
            "scene_id": "s1",
            "elements": [{"kind": "text", "id": "t", "content": content}],
            "frame": {"frame_id": "board"},
        }
    )
    assert isinstance(request, RenderRequest)
    return request


def test_the_first_scene_for_a_frame_is_a_show_and_the_next_a_push() -> None:
    transport = Scripted(_shown(), _shown())
    client, _ends, _ended = _owner(transport)

    client.render(_scene("first"))
    client.render(_scene("second"))

    first, second = transport.frame_of(0), transport.frame_of(1)
    assert first["request_id"]["number"] == 1  # type: ignore[index]  # JSON object
    assert first.get("push") is None
    assert second["push"]["number"] == 1  # type: ignore[index]  # JSON object
    assert second.get("request_id") is None


def test_shows_and_pushes_share_one_process_nonce() -> None:
    transport = Scripted(_shown(), _shown())
    client, _ends, _ended = _owner(transport)

    client.render(_scene("first"))
    client.render(_scene("second"))

    show = transport.frame_of(0)["request_id"]
    push = transport.frame_of(1)["push"]
    assert show["nonce"] == push["nonce"]  # type: ignore[index]  # JSON objects


def test_a_timed_out_show_is_asked_about_and_reads_dropped() -> None:
    transport = Scripted(HubUnavailableError("stalled"), _outcome("dropped"))
    client, _ends, _ended = _owner(transport)

    result = client.render(_scene())

    asked = transport.calls[1].path
    sent = transport.frame_of(0)["request_id"]
    assert asked == f"/display/shows/{sent['nonce']}/{sent['number']}/outcome"  # type: ignore[index]  # JSON object
    assert isinstance(result, OpError)
    assert result.code == "timeout"


def test_a_timed_out_show_the_hub_applied_reads_applied_with_its_generation() -> None:
    applied = HttpResponse(
        status=200,
        body=json.dumps(
            {
                "kind": "ok",
                "outcome": "applied",
                "frame_generation": {"boot": "b", "serial": 4},
            }
        ).encode(),
    )
    client, _ends, _ended = _owner(Scripted(HubUnavailableError("stalled"), applied))

    result = client.render(_scene())

    assert isinstance(result, SceneShown)
    assert result.frame_generation == FrameGeneration(boot="b", serial=4)


def test_a_scene_the_hub_says_has_no_frame_makes_the_next_one_a_show() -> None:
    transport = Scripted(_shown(), _gone(), _shown())
    client, ends, _ended = _owner(transport)
    # A refusal releases a frame only once a handshake has run the owed ends.
    asyncio.run(ends.settled(()))

    client.render(_scene("first"))
    gone = client.render(_scene("push"))
    client.render(_scene("again"))

    assert isinstance(gone, OpError)
    assert gone.frame_gone()
    assert transport.frame_of(2).get("request_id") is not None


def test_an_end_the_owner_ran_drops_the_push_held_for_its_frame() -> None:
    retry = HttpResponse(
        status=409,
        body=json.dumps(
            {"detail": "busy", "code": "rejected", "retryable": True}
        ).encode(),
    )
    transport = Scripted(_shown(), retry)
    client, ends, ended = _owner(transport)
    client.render(_scene("first"))
    client.render(_scene("buffered"))

    class _Wire:
        async def send(self, text: str) -> None:
            """The acknowledgement is not observed."""

    ends.bind(_Wire())
    asyncio.run(ends.handle("board", _GEN))
    client._scenes.replay(lambda _push, _shown: None)

    assert ended == ["board"]
    assert len(transport.calls) == 2, "the replay sent a scene for an ended frame"


def test_an_end_the_owner_ran_makes_its_next_scene_a_show() -> None:
    transport = Scripted(_shown(), _shown())
    client, ends, _ended = _owner(transport)
    client.render(_scene("first"))

    class _Wire:
        async def send(self, text: str) -> None:
            """The acknowledgement is not observed."""

    ends.bind(_Wire())
    asyncio.run(ends.handle("board", _GEN))
    client.render(_scene("shown again"))

    assert transport.frame_of(1).get("request_id") is not None


def test_a_show_that_stalls_with_no_end_server_raises() -> None:
    transport = Scripted(HubUnavailableError("stalled"))
    client = _RestTransport(transport, _IDENTITY)

    with pytest.raises(HubUnavailableError):
        client.render(_scene())
