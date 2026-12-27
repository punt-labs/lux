"""After a Hub restart a menu click opens the frame again; a refresh does not."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable

import pytest

from punt_lux.client._rest_transport import _RestTransport
from punt_lux.client.end_server import EndHandler, EndServer
from punt_lux.client.hub_client import LuxHubClient
from punt_lux.client.push_buffer import PushBuffer
from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_transport import HttpResponse
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.messages.kept_frame import KeptFrame
from punt_lux.wire.model.messages.listen import CallbackFrame, ReadyFrame
from punt_lux.wire.model.owner_counts import PushNumber
from punt_lux.wire.operations import OpError, RenderRequest, Scope, UpdateRequest

_IDENTITY = ClientIdentity(kind="app", name="voxd", repo="/w/vox")


def _reply(status: int, **body: object) -> HttpResponse:
    return HttpResponse(status=status, body=json.dumps(body).encode())


def _ok() -> HttpResponse:
    return _reply(200, kind="ok")


def _shown() -> HttpResponse:
    generation = {"boot": "b", "serial": 1}
    return _reply(200, kind="ok", scene_id="s1", frame_generation=generation)


def _gone() -> HttpResponse:
    return _reply(404, detail="no content", code="not_found", retryable=False)


class _Hub:
    """Answer each REST call with the next reply and keep the calls."""

    def __init__(self, *replies: HttpResponse) -> None:
        self._replies = list(replies)
        self.calls: list[HttpCall] = []

    def request(self, call: HttpCall) -> HttpResponse:
        self.calls.append(call)
        return self._replies.pop(0)

    def is_show(self, index: int) -> bool:
        body = json.loads(self.calls[index].body or b"{}")
        return body["frame"].get("request_id") is not None


class _Connection:
    """A websocket: a ready handshake, then the clicks, then silence."""

    def __init__(self, *clicks: str, kept: tuple[KeptFrame, ...] = ()) -> None:
        self._kept = kept
        self._frames = [CallbackFrame(callback_id=c).model_dump_json() for c in clicks]

    async def recv(self) -> str:
        return ReadyFrame(connection_id="c", kept_frames=self._kept).model_dump_json()

    async def send(self, text: str) -> None:
        """What the owner sends is not observed."""

    def __aiter__(self) -> _Connection:
        return self

    async def __anext__(self) -> str:
        if not self._frames:
            raise StopAsyncIteration
        return self._frames.pop(0)


def _scene() -> RenderRequest:
    request = RenderRequest.parse(
        {
            "scene_id": "s1",
            "elements": [{"kind": "text", "id": "t", "content": "now playing"}],
            "frame": {"frame_id": "board"},
        }
    )
    assert isinstance(request, RenderRequest)
    return request


def _owner(
    hub: _Hub, end: EndHandler = lambda _frame_id, _generation: None
) -> tuple[_RestTransport, EndServer]:
    ends = EndServer(end)
    return _RestTransport(hub, _IDENTITY, ends), ends


def _listen(client: _RestTransport, ends: EndServer, connection: _Connection) -> None:
    """Run one session of the listen leg; each click renders the scene."""

    def open_window(_callback_id: str) -> None:
        client.render(_scene())

    leg = LuxHubClient(
        "ws://127.0.0.1:0/ws",
        _IDENTITY,
        on_callback=open_window,
        on_event=lambda _topic, _payload: None,
        ends=ends,
    )
    asyncio.run(leg._run_session(connection))  # type: ignore[arg-type]  # structural fake


def test_the_click_after_a_restart_shows_the_frame() -> None:
    hub = _Hub(_ok(), _shown(), _shown())
    client, ends = _owner(hub)
    client.register_callback("music", "Music", "board")
    client.render(_scene())

    _listen(client, ends, _Connection("music"))

    assert hub.is_show(2), "the click was sent as a push the Hub would refuse"


def test_a_refresh_after_a_restart_stays_a_push() -> None:
    hub = _Hub(_ok(), _shown(), _gone())
    client, ends = _owner(hub)
    client.register_callback("music", "Music", "board")
    client.render(_scene())

    _listen(client, ends, _Connection())
    refused = client.render(_scene())

    assert not hub.is_show(2), "a refresh nobody clicked for would open a window"
    assert isinstance(refused, OpError)


def test_a_click_on_an_entry_with_no_frame_leaves_the_frame_held() -> None:
    hub = _Hub(_ok(), _shown(), _shown())
    client, ends = _owner(hub)
    client.register_callback("new", "New terminal")
    client.render(_scene())

    _listen(client, ends, _Connection("new"))

    assert not hub.is_show(2)


def test_a_reconnect_with_the_frame_kept_still_pushes() -> None:
    hub = _Hub(_shown(), _shown())
    client, ends = _owner(hub)
    client.render(_scene())
    kept = KeptFrame(
        frame_id="board",
        generation=FrameGeneration(boot="b", serial=1),
        scene_ids=("s1",),
    )

    _listen(client, ends, _Connection(kept=(kept,)))
    client.render(_scene())

    assert not hub.is_show(1)


def test_a_refused_update_leaves_the_next_scene_a_push() -> None:
    hub = _Hub(_shown(), _gone(), _gone())
    client, _ends = _owner(hub)
    client.render(_scene())
    patch = UpdateRequest.parse([{"id": "t", "set": {"content": "next"}}])

    client.update("s1", patch, scope=Scope.client_side(_IDENTITY.connection_id))
    client.render(_scene())

    assert not hub.is_show(2), "a refresh after a refused update opens a window"


def test_a_refused_push_does_not_bring_back_a_window_the_user_closed() -> None:
    # The close happened while no leg was up: the Hub removed the content and
    # still owes the end, which only the next handshake delivers.
    hub = _Hub(_ok(), _shown(), _gone(), _gone())
    client, _ends = _owner(hub)
    client.register_callback("music", "Music", "board")
    client.render(_scene())

    client.render(_scene())
    client.render(_scene())

    assert not hub.is_show(3), "a show before the handshake reopens the closed window"


def _remove_frame(client: _RestTransport, scope: Scope) -> None:
    client.remove_frame("board", scope=scope)


def _clear_all(client: _RestTransport, scope: Scope) -> None:
    client.clear(scope=scope)


@pytest.mark.parametrize("remove", [_remove_frame, _clear_all])
def test_an_owner_that_removed_its_frame_can_show_it_again(
    remove: Callable[[_RestTransport, Scope], None],
) -> None:
    hub = _Hub(_ok(), _shown(), _ok(), _shown())
    client, _ends = _owner(hub)
    client.register_callback("music", "Music", "board")
    client.render(_scene())

    remove(client, Scope.client_side(_IDENTITY.connection_id))
    client.render(_scene())

    assert hub.is_show(3), "the owner's own removal left the frame stuck"


def test_clearing_an_unframed_scene_lets_it_be_shown_again() -> None:
    unframed = RenderRequest.parse(
        {"scene_id": "s1", "elements": [{"kind": "text", "id": "t", "content": "x"}]}
    )
    assert isinstance(unframed, RenderRequest)
    hub = _Hub(_ok(), _shown(), _ok(), _shown())
    client, _ends = _owner(hub)
    client.register_callback("music", "Music", "s1")
    client.render(unframed)

    client.clear_scene("s1", scope=Scope.client_side(_IDENTITY.connection_id))
    client.render(unframed)

    assert json.loads(hub.calls[3].body or b"{}")["frame"]["request_id"]


class _Sender:
    async def send(self, message: str) -> None:
        del message


def _connect(ends: EndServer, *owed: FrameGeneration) -> None:
    """Run a handshake: bind the leg, run the owed ends, then settle."""

    async def handshake() -> None:
        ends.bind(_Sender())
        for generation in owed:
            await ends.handle("board", generation)
        await ends.settled(())

    asyncio.run(handshake())


def test_an_owed_close_refused_while_the_leg_is_down_is_not_reopened() -> None:
    ended: list[str] = []

    def end(frame_id: str, _generation: FrameGeneration) -> None:
        ended.append(frame_id)

    hub = _Hub(_shown(), _gone(), _gone())
    client, ends = _owner(hub, end)
    _connect(ends)
    client.render(_scene())
    ends.cancel_all()

    client.render(_scene())
    client.render(_scene())
    _connect(ends, FrameGeneration(boot="b", serial=1))

    assert (ended, len(hub.calls), hub.is_show(2)) == (["board"], 3, False)


def test_refreshes_after_a_restart_never_open_a_named_frame() -> None:
    hub = _Hub(_ok(), _shown(), _gone(), _gone(), _gone(), _shown())
    client, ends = _owner(hub)
    client.register_callback("music", "Music", "board")
    _connect(ends)
    client.render(_scene())

    for _ in range(3):
        client.render(_scene())
    _listen(client, ends, _Connection("music"))

    opened = [hub.is_show(index) for index in range(2, 6)]
    assert opened == [False, False, False, True]


@pytest.mark.parametrize("remove", [_remove_frame, _clear_all])
def test_removing_content_the_hub_already_lost_lets_it_be_shown_again(
    remove: Callable[[_RestTransport, Scope], None],
) -> None:
    hub = _Hub(_ok(), _shown(), _gone(), _shown())
    client, _ends = _owner(hub)
    client.register_callback("music", "Music", "board")
    client.render(_scene())

    remove(client, Scope.client_side(_IDENTITY.connection_id))
    client.render(_scene())

    assert hub.is_show(3), "a frame the Hub lost could not be opened on purpose"


def test_a_removal_refused_for_another_reason_keeps_the_frame() -> None:
    busy = _reply(409, detail="busy", code="rejected", retryable=True)
    hub = _Hub(_ok(), _shown(), busy, _shown())
    client, _ends = _owner(hub)
    client.register_callback("music", "Music", "board")
    client.render(_scene())

    client.remove_frame("board", scope=Scope.client_side(_IDENTITY.connection_id))
    client.render(_scene())

    assert not hub.is_show(3)


def _busy() -> HttpResponse:
    return _reply(409, detail="busy", code="rejected", retryable=True)


@pytest.mark.parametrize("remove", [_remove_frame, _clear_all])
def test_a_scene_buffered_before_a_removal_is_not_replayed_over_the_next(
    remove: Callable[[_RestTransport, Scope], None],
) -> None:
    hub = _Hub(_shown(), _busy(), _ok(), _shown())
    client, ends = _owner(hub)
    client.render(_scene())
    client.render(_scene())

    remove(client, Scope.client_side(_IDENTITY.connection_id))
    client.render(_scene())
    _connect(ends)

    assert len(hub.calls) == 4, "the removed scene was sent again"


def test_a_frame_whose_entry_was_withdrawn_is_released_by_a_refusal() -> None:
    hub = _Hub(_ok(), _ok(), _shown(), _gone(), _shown())
    client, ends = _owner(hub)
    client.register_callback("music", "Music", "board")
    client.unregister_callback("music")
    _connect(ends)
    client.render(_scene())

    client.render(_scene())
    client.render(_scene())

    assert hub.is_show(4), "no entry is left to click, yet the frame stays held"


def test_clearing_a_scene_inside_a_named_frame_releases_nothing() -> None:
    hub = _Hub(_ok(), _shown(), _ok(), _shown())
    client, _ends = _owner(hub)
    client.register_callback("music", "Music", "board")
    client.render(_scene())

    client.clear_scene("s1", scope=Scope.client_side(_IDENTITY.connection_id))
    client.render(_scene())

    assert not hub.is_show(3)


def test_a_click_drops_the_scene_buffered_before_it() -> None:
    hub = _Hub(_ok(), _shown(), _busy(), _shown())
    client, ends = _owner(hub)
    client.register_callback("music", "Music", "board")
    client.render(_scene())
    client.render(_scene())

    ends.clicked("music")
    client.render(_scene())
    _connect(ends)

    assert len(hub.calls) == 4, "an older scene was replayed over the clicked one"


def _scene_as(scene_id: str, frame_id: str = "board") -> RenderRequest:
    request = RenderRequest.parse(
        {
            "scene_id": scene_id,
            "elements": [{"kind": "text", "id": "t", "content": "hi"}],
            "frame": {"frame_id": frame_id},
        }
    )
    assert isinstance(request, RenderRequest)
    return request


@pytest.mark.parametrize("answer", [_ok, _gone])
def test_clearing_a_scene_drops_its_unsent_push(
    answer: Callable[[], HttpResponse],
) -> None:
    hub = _Hub(_shown(), _busy(), answer(), _shown())
    client, ends = _owner(hub)
    client.render(_scene_as("s1"))
    client.render(_scene_as("s1"))

    client.clear_scene("s1", scope=Scope.client_side(_IDENTITY.connection_id))
    _connect(ends)

    assert len(hub.calls) == 3, "the cleared scene came back"


def test_clearing_a_scene_keeps_another_scenes_push_under_that_frame_id() -> None:
    hub = _Hub(_shown(), _busy(), _ok(), _shown())
    client, ends = _owner(hub)
    client.render(_scene_as("details", "board"))
    client.render(_scene_as("details", "board"))

    client.clear_scene("board", scope=Scope.client_side(_IDENTITY.connection_id))
    _connect(ends)

    assert len(hub.calls) == 4, "the other scene's update was lost"


def test_a_push_dropped_while_the_replay_runs_is_not_sent() -> None:
    buffer = PushBuffer()
    sent: list[str] = []

    def busy(_request: RenderRequest) -> OpError:
        return OpError(code="rejected", reason="busy", retryable=True)

    for frame_id in ("a", "b"):
        buffer.push(
            _scene_as(frame_id, frame_id).pushed(PushNumber(nonce="n", number=1)), busy
        )

    def send(request: RenderRequest) -> OpError:
        sent.append(request.frame_key())
        buffer.forget("b")
        return busy(request)

    buffer.replay(send)

    assert sent == ["a"]
