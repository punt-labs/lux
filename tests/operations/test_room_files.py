"""The Files provider cannot publish work for a visit that has ended."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.client_calls import ClientCalls
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.local_host import LocalHost
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.messages.relay_frames import ReplyFrame
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations import OpError, RenderRequest, SceneShown
from punt_lux.wire.operations.files_requests import OpenFilesRequest
from punt_lux.wire.operations.service_requests import RegisterServiceRequest
from tests.operations.test_room_access import ALICE, BOB, Placement
from tests.rest._fakes import make_facade

if TYPE_CHECKING:
    from punt_lux.hub.client_calls import PendingCall


class Provider:
    def __init__(self, away: str | None) -> None:
        self.p = Placement()
        self.away = away
        self.scope = BOB
        self.ops = make_facade(
            factory=self.p.factory, rooms=self.p.access, display_port=self.p
        )
        self.calls = ClientCalls()
        self.session = self.calls.open_session()
        self.shown: SceneShown | OpError | None = None
        self.body: dict[str, object] = {
            "scene_id": "files",
            "elements": [{"kind": "text", "id": "t", "content": "page"}],
        }
        identity = ClientIdentity(kind="app", name="files", host=LocalHost.name())
        self.p.factory.lifecycle.attach(BOB.connection_id, identity, self, UNOBSERVED)
        self.p.factory.lifecycle.identify(ALICE.connection_id, identity, UNOBSERVED)
        result = self.ops.register_service(
            RegisterServiceRequest(service="files"), scope=BOB
        )
        assert not isinstance(result, OpError)

    def wake(self) -> None:
        pass

    def relay(
        self, service: str, operation: str, payload: dict[str, object], *, origin: str
    ) -> PendingCall:
        call = self.calls.enter(self.session, service, operation, payload)
        if self.away is not None:
            self.p.move(self.away)
            self.p.move("blue")
        if "files_permit" in payload:
            self.body["files_permit"] = payload["files_permit"]
        self.shown = self.ops.render(RenderRequest.parse(self.body), scope=self.scope)
        reply = ReplyFrame(request_id=call.frame.request_id, payload={"path": "/tmp"})
        self.calls.reply(self.session, reply)
        return call


@pytest.mark.parametrize("away", ["gold", ""])
def test_files_cannot_commit_after_leave_return(away: str) -> None:
    provider = Provider(away)
    result = provider.ops.open_files(OpenFilesRequest(path="/tmp"), scope=ALICE)
    assert isinstance(result, OpError)
    assert isinstance(provider.shown, OpError)
    assert not provider.p.store.all_scene_ids()


def test_files_commit_is_single_use() -> None:
    provider = Provider(None)
    result = provider.ops.open_files(OpenFilesRequest(path="/tmp"), scope=ALICE)
    assert not isinstance(result, OpError)
    assert isinstance(provider.shown, SceneShown)
    assert isinstance(
        provider.ops.render(RenderRequest.parse(provider.body), scope=BOB), OpError
    )


@pytest.mark.parametrize("session", ["0a1b2c3d.7", ""])
def test_delegated_frame_keeps_the_requesters_origin(session: str) -> None:
    provider = Provider(None)
    provider.scope = BOB.from_terminal(TerminalOrigin("deadbeef.9"))
    origin = TerminalOrigin(session)
    opened = provider.ops.open_files(
        OpenFilesRequest(path="/tmp"), scope=ALICE.from_terminal(origin)
    )
    assert not isinstance(opened, OpError), opened
    (scene,) = provider.p.store.live_scene_ids()
    frame = provider.p.store.frames.presentation_for(scene)
    assert frame.message(scene, []).frame_origin == origin
