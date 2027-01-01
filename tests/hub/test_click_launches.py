"""A launch can wait for one specific Display close to finish."""

from punt_lux.hub.frame_end_outcome import FrameEndRelayed
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.session_callback import CallbackInvocation, SessionCallback
from tests.hub.owned_frame_rig import Rig
from tests.rest._fakes import DEFAULT_CONNECTION, make_client

_OWNER = DEFAULT_CONNECTION
_FRAME = ConnectionScopedId.compose(_OWNER, "board")
_SCENE = SceneId(ConnectionScopedId.compose(_OWNER, "song"))
_ENTRY = SessionCallback(id="play", label="Music", frame_id="board")


def _connect(rig: Rig) -> None:
    rig.connect(_OWNER)
    rig.factory.lifecycle.register_callback(_OWNER, _ENTRY, UNOBSERVED)


def _playing() -> Rig:
    rig = Rig(GracePeriod.default())
    _connect(rig)
    _show(rig, _click(rig))
    return rig


def _show(rig: Rig, click: Scope) -> None:
    result = make_client(factory=rig.factory).put(
        "/scenes/song",
        headers={"X-Lux-Launch": click.launch},
        json={
            "scene_id": "song",
            "frame": {"frame_id": "board", "lifetime": "owned", "end_action": "owner"},
            "elements": [{"kind": "text", "id": "t", "content": "Playing"}],
        },
    )
    assert result.status_code == 200, result.text


def _close(rig: Rig) -> FrameEndRelayed:
    frames = rig.factory.display.frames
    request = frames.end_frame(_FRAME, _SCENE, frames.generation_of(_FRAME))
    assert isinstance(request, FrameEndRelayed)
    return request


def _click(rig: Rig) -> Scope:
    key = rig.factory.display.launches.issue(_OWNER, "a" * 32, "play")
    assert key
    return Scope.in_process(_OWNER).from_click(key)


def test_only_the_later_click_survives_retirement() -> None:
    rig = _playing()
    store = rig.factory.display
    before = _click(rig)
    assert store.launches.permits(before, _FRAME, _SCENE)
    request = _close(rig)
    after = _click(rig)
    callback = CallbackInvocation(_OWNER, "play", launch=after.launch)
    assert store.launches.delivers(callback)
    assert not store.launches.permits(after, _FRAME, _SCENE)
    store.frames.remove_frame(_FRAME)
    store.frames.end_answered(request)
    assert not store.launches.permits(before, _FRAME, _SCENE)
    assert store.launches.delivers(callback)
    assert store.launches.permits(after, _FRAME, _SCENE)
    permit = store.launches.admit(after, _FRAME, _SCENE)
    assert permit is not None
    rig.disconnect(_OWNER, rig.legs[_OWNER])
    _connect(rig)
    assert not store.launches.delivers(callback)
    assert not permit.take(after, _FRAME, _SCENE)
    assert not store.launches.permits(after, _FRAME, _SCENE)


def test_end_by_client_does_not_authorize_reopen() -> None:
    rig = _playing()
    store = rig.factory.display
    assert isinstance(store.frames.end_current(_FRAME), FrameEndRelayed)
    click = _click(rig)
    store.frames.remove_frame(_FRAME)
    assert not store.launches.permits(click, _FRAME, _SCENE)


def test_late_owner_answer_cannot_cancel_the_replacements_close() -> None:
    rig = _playing()
    store = rig.factory.display
    old = _close(rig)
    stale = _click(rig)
    store.frames.remove_frame(_FRAME)
    _show(rig, _click(rig))
    current = _close(rig)
    fresh = _click(rig)
    store.frames.end_answered(old)
    assert not store.frames.owner_lost(old)
    assert store.frames.has_content(_FRAME)
    assert store.frames.generation_of(_FRAME) == current.generation
    store.frames.remove_frame(_FRAME)
    assert not store.launches.permits(stale, _FRAME, _SCENE)
    assert store.launches.permits(fresh, _FRAME, _SCENE)


def test_answer_while_still_open_cancels_waiting_click() -> None:
    rig = _playing()
    store = rig.factory.display
    request = _close(rig)
    click = _click(rig)
    store.frames.end_answered(request)
    _close(rig)
    store.frames.remove_frame(_FRAME)
    assert not store.launches.permits(click, _FRAME, _SCENE)
