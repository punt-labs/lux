"""An owner's handshake: adopt what the Hub kept, then run on_connect."""

from __future__ import annotations

import asyncio

from punt_lux.client.end_server import EndServer
from punt_lux.client.hub_client import ConnectHandler, LuxHubClient
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.messages.kept_frame import KeptFrame
from punt_lux.wire.model.messages.listen import ReadyFrame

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
