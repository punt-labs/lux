"""A client refuses to show an ``owner``-ended frame it has no end handler for."""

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
from punt_lux.wire.operations import (
    RenderDashboardRequest,
    RenderRequest,
    RenderTableRequest,
)
from punt_lux.wire.operations.render import FrameSpec
from tests.client.test_rest_transport import CannedTransport

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine

_OK = HttpResponse(status=200, body=b'{"kind":"ok","scene_id":"music"}')
type _Show = Callable[[LuxClient, FrameSpec], Coroutine[object, object, object]]


def _client() -> tuple[LuxClient, CannedTransport]:
    http = CannedTransport(_OK)
    identity = ClientIdentity(kind="app", name="voxd", repo="/w/vox")
    return LuxClient(_RestTransport(http, identity), identity), http


def _frame(end_action: str, lifetime: str = "owned") -> FrameSpec:
    return FrameSpec(
        lifetime=lifetime,  # type: ignore[arg-type]  # a Literal; the test passes both
        end_action=end_action,  # type: ignore[arg-type]
    )


async def _render(client: LuxClient, frame: FrameSpec) -> object:
    text = {"kind": "text", "id": "t", "content": "hi"}
    request = RenderRequest.model_validate(
        {"scene_id": "music", "elements": [text], "frame": frame.model_dump()}
    )
    return await client.scene.show(request)


async def _table(client: LuxClient, frame: FrameSpec) -> object:
    request = RenderTableRequest(
        scene_id="music", columns=["a"], rows=[["1"]], frame=frame
    )
    return await client.scene.table(request)


async def _dashboard(client: LuxClient, frame: FrameSpec) -> object:
    request = RenderDashboardRequest(scene_id="music", frame=frame)
    return await client.scene.dashboard(request)


_SHOWS = pytest.mark.parametrize("show", [_render, _table, _dashboard])


def _listen(
    monkeypatch: pytest.MonkeyPatch, client: LuxClient, ends: EndServer | None
) -> None:
    monkeypatch.setattr(
        "punt_lux.client._rest_transport.LuxHubClient.connect",
        MagicMock(return_value=MagicMock()),
    )
    client.listener(
        on_callback=lambda _id: None, on_event=lambda _t, _p: None, ends=ends
    )


@_SHOWS
def test_showing_an_owner_frame_with_no_end_server_raises_a_clear_error(
    show: _Show,
) -> None:
    client, http = _client()

    with pytest.raises(ProgrammerError, match="EndServer"):
        asyncio.run(show(client, _frame("owner")))

    assert http.call is None


@_SHOWS
def test_showing_an_owner_frame_after_building_the_listener_with_an_end_server(
    show: _Show, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, http = _client()
    _listen(monkeypatch, client, EndServer(lambda _frame, _generation: None))

    asyncio.run(show(client, _frame("owner")))

    assert http.call is not None


def test_a_listener_built_without_an_end_server_does_not_allow_owner_frames(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = _client()
    _listen(monkeypatch, client, None)

    with pytest.raises(ProgrammerError, match="EndServer"):
        asyncio.run(_render(client, _frame("owner")))


@_SHOWS
def test_hub_remove_and_none_frames_need_no_end_server(show: _Show) -> None:
    client, http = _client()

    asyncio.run(show(client, _frame("hub_remove", lifetime="detached")))
    first = http.call
    asyncio.run(show(client, _frame("none", lifetime="detached")))

    assert first is not None
    assert http.call is not None
