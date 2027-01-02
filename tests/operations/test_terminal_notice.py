"""The helper may refresh only its current, healthy configuration notice."""

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.quarantine_record import QuarantineRecord
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.operations.terminal_windows import TerminalWindows
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.owner_counts import PushNumber
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.render import FrameFlags, FrameSpec, RenderRequest
from tests.rest._fakes import SilentListener


def _request(scene: str, title: str) -> RenderRequest:
    return RenderRequest(
        scene_id=scene,
        title=title,
        elements=[{"kind": "text", "id": "line0", "content": "notice"}],
        frame=FrameSpec(
            frame_id=f"{scene}.a0b1c2d3",
            lifetime="owned",
            flags=FrameFlags(floating=True),
        ),
    )


@pytest.mark.parametrize(
    ("scene", "title", "refreshable"),
    [
        ("terminals-problems", "terminals.toml", True),
        ("terminals-refused", "Terminal not started", False),
        ("terminals-refused", "Terminal may not have started", False),
    ],
)
def test_notice_lifetime(scene: str, title: str, refreshable: bool) -> None:
    factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
    store = factory.display
    identity = ClientIdentity.terminal_daemon(30)
    owner = identity.connection_id
    factory.lifecycle.attach(owner, identity, SilentListener(), UNOBSERVED)
    scope = Scope.in_process(owner)
    windows = TerminalWindows(store, scope)
    request = _request(scene, title)
    push = request.pushed(PushNumber(nonce="keeper", number=1))
    sid = SceneId(ConnectionScopedId.compose(owner, scene))
    target = request.presentation().scoped(owner)
    with store.write_lock():
        assert isinstance(windows.admit(push), OpError)
        assert windows.admit(request) is scope
        roots = [TextElement(id="line0", content="notice")]
        store.show_scene(scope, sid, roots, target)
        assert windows.owns(target.frame_id)
        assert (windows.admit(push) is scope) is refreshable
        store.quarantine(sid, QuarantineRecord(death_count=2, last_death_at=42.0))
        assert isinstance(windows.admit(request), OpError)
        store.frames.end_current(target.frame_id)
        assert not windows.owns(target.frame_id)
        assert isinstance(windows.admit(request), OpError)
