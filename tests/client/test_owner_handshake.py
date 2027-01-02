"""An owner's handshake: adopt what the Hub kept, then run on_connect."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable

from punt_lux.client.end_server import EndServer
from punt_lux.client.hub_client import ConnectHandler, LuxHubClient
from punt_lux.client.push_buffer import PushBuffer
from punt_lux.client.push_replay import PushReplay
from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.messages.kept_frame import KeptFrame
from punt_lux.wire.model.messages.listen import ReadyFrame
from punt_lux.wire.model.owner_counts import PushNumber
from punt_lux.wire.operations import OpError, RenderRequest, SceneShown

_BOOT = "boot-a"


class _Connection:
    """A websocket: a ready handshake listing kept frames, then silence."""

    def __init__(self, kept: tuple[KeptFrame, ...] = ()) -> None:
        self._kept = kept
        self.sent: list[str] = []

    async def close(self) -> None:
        """Closing is not observed."""

    async def recv(self) -> str:
        return ReadyFrame(connection_id="c", kept_frames=self._kept).model_dump_json()

    async def send(self, text: str) -> None:
        self.sent.append(text)

    def __aiter__(self) -> _Connection:
        return self

    async def __anext__(self) -> str:
        raise StopAsyncIteration


def _kept(frame_id: str, serial: int) -> KeptFrame:
    return KeptFrame(
        frame_id=frame_id,
        generation=FrameGeneration(boot=_BOOT, serial=serial),
        scene_ids=("s1",),
    )


def _client(ends: EndServer, on_connect: ConnectHandler | None = None) -> LuxHubClient:
    return LuxHubClient(
        "ws://127.0.0.1:0/ws",
        ClientIdentity(kind="app", name="voxd", repo="/w/vox"),
        on_callback=lambda _id: None,
        on_event=lambda _topic, _payload: None,
        ends=ends,
        on_connect=on_connect,
    )


def _run(client: LuxHubClient, connection: _Connection) -> None:
    asyncio.run(client._run_session(connection))  # type: ignore[arg-type]  # structural fake


def test_restarted_owner_adopts_kept_frame_before_on_connect() -> None:
    replayed: list[str] = []
    ends = EndServer(lambda frame_id, _generation: replayed.append(frame_id))

    async def on_connect() -> None:
        # An end for an older showing is skipped only if the owner holds the kept one.
        await ends.handle("board", FrameGeneration(boot=_BOOT, serial=2))

    _run(_client(ends, on_connect), _Connection((_kept("board", 3),)))

    assert replayed == []


def _scene(frame: str, content: str) -> RenderRequest:
    """A numbered push of ``content`` into ``frame``."""
    request = RenderRequest.parse(
        {
            "scene_id": "s1",
            "elements": [{"kind": "text", "id": "t", "content": content}],
            "frame": {"frame_id": frame},
        }
    )
    assert isinstance(request, RenderRequest)
    return request.pushed(PushNumber(nonce="n", number=1))


def _buffered(*frames: str) -> PushBuffer:
    """A buffer holding a push for each frame, made while luxd was unreachable."""
    buffer = PushBuffer()

    def down(_push: RenderRequest) -> SceneShown:
        raise HubUnavailableError("luxd is down")

    for frame in frames:
        with contextlib.suppress(HubUnavailableError):
            buffer.push(_scene(frame, f"latest of {frame}"), down)
    return buffer


class _Held:
    """The pushes an owner holds, replayed through a send that answers as told."""

    def __init__(
        self,
        buffer: PushBuffer,
        events: list[str],
        answer: SceneShown | OpError | None,
    ) -> None:
        self._buffer = buffer
        self._events = events
        self._answer = answer

    def discard_pending(self, frame_id: str) -> None:
        self._buffer.discard_pending(frame_id)

    def forget(self, frame_id: str) -> None:
        self._buffer.forget(frame_id)

    def forget_scene(self, scene_id: str) -> None:
        self._buffer.forget_scene(scene_id)

    def forget_all(self) -> None:
        self._buffer.forget_all()

    def share(self, pushes: PushBuffer) -> None:
        self._buffer = pushes

    def bequeath(self, heir: PushReplay) -> None:
        heir.share(self._buffer)

    def replay(
        self, shown: Callable[[RenderRequest, SceneShown | OpError], None]
    ) -> None:
        def send(push: RenderRequest) -> SceneShown | OpError:
            self._events.append(f"replay:{push.frame_key()}")
            result = (
                SceneShown(scene_id=push.scene_id)
                if self._answer is None
                else self._answer
            )
            shown(push, result)
            return result

        self._buffer.replay(send)


def _replaying(
    buffer: PushBuffer, events: list[str], answer: SceneShown | OpError | None = None
) -> LuxHubClient:
    ends = EndServer(None)
    ends.replay_through(_Held(buffer, events, answer))
    return LuxHubClient(
        "ws://127.0.0.1:0/ws",
        ClientIdentity(kind="app", name="voxd", repo="/w/vox"),
        on_callback=lambda _id: None,
        on_event=lambda _topic, _payload: None,
        on_connect=lambda: events.append("connect"),
        ends=ends,
    )


def test_stale_relay_keeps_replacement_key_and_pending_update() -> None:
    events: list[str] = []
    buffer = _buffered("board")
    buffer.remember_patch_key("board", SceneShown(scene_id="board", patch_key="new"))
    ends = EndServer(lambda _frame, _generation: events.append("closed"))
    ends.replay_through(_Held(buffer, events, None))
    ends.note_generation("board", FrameGeneration(boot=_BOOT, serial=2))

    async def reconnect() -> None:
        payload = {"frame_id": "board", "generation": {"boot": _BOOT, "serial": 1}}
        assert await ends.serve_request("frame", "end", payload) == {}
        await ends.settled(())

    asyncio.run(reconnect())
    assert (buffer.patch_key("board"), events) == ("new", ["replay:board"])


def test_reconnect_replays_latest_attempted_scene_without_app_change() -> None:
    events: list[str] = []

    _run(_replaying(_buffered("board"), events), _Connection())

    assert events == ["replay:board", "connect"]


def test_permanently_refused_buffered_scene_is_cleared_and_on_connect_runs() -> None:
    events: list[str] = []
    buffer = _buffered("board")
    refusal = OpError(code="rejected", reason="never")

    _run(_replaying(buffer, events, refusal), _Connection())
    _run(_replaying(buffer, events, refusal), _Connection())

    assert events == ["replay:board", "connect", "connect"]


def test_retryably_refused_buffered_scene_stays_buffered_and_on_connect_runs() -> None:
    events: list[str] = []
    buffer = _buffered("board")
    refusal = OpError(code="rejected", reason="later", retryable=True)

    _run(_replaying(buffer, events, refusal), _Connection())
    _run(_replaying(buffer, events, refusal), _Connection())

    assert events == ["replay:board", "connect", "replay:board", "connect"]
