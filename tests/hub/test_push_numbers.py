"""The Hub applies a push only if it is newer than the one the frame holds (DES-109)."""

from __future__ import annotations

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.text import TextElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.owner_counts import PushNumber
from punt_lux.wire.operations import OpError
from tests.hub.owned_frame_rig import Rig

_OWNER = ConnectionId("agent-1")


def _push(nonce: str, number: int) -> PushNumber:
    return PushNumber(nonce=nonce, number=number)


def _text(content: str) -> list[dict[str, object]]:
    return [{"kind": "text", "id": "t", "content": content}]


def _pushed(rig: Rig, push: PushNumber, content: str, frame: str = "board") -> None:
    shown = rig.show(_OWNER, "s1", frame=frame, elements=_text(content), push=push)
    assert not isinstance(shown, OpError), shown


def _content(rig: Rig) -> str:
    scene = SceneId(ConnectionScopedId.compose(_OWNER, "s1"))
    (root,) = rig.factory.display.scene_roots(scene)
    assert isinstance(root, TextElement)
    return root.content


def _rig() -> Rig:
    """A store whose owner has shown its frame, so its pushes have somewhere to go."""
    rig = Rig(GracePeriod.default())
    rig.connect(_OWNER)
    shown = rig.show(_OWNER, "s1", elements=_text("shown"))
    assert not isinstance(shown, OpError), shown
    return rig


def test_restarted_owner_first_push_applies_when_hub_holds_older_process_number() -> (
    None
):
    rig = _rig()
    _pushed(rig, _push("a", 2), "old process")

    _pushed(rig, _push("b", 1), "new process")

    assert _content(rig) == "new process"


def test_an_older_push_of_the_same_process_changes_nothing() -> None:
    rig = _rig()
    _pushed(rig, _push("a", 2), "newer")

    _pushed(rig, _push("a", 1), "older")

    assert _content(rig) == "newer"


def test_reshowing_a_frame_resets_the_held_push_number() -> None:
    rig = _rig()
    _pushed(rig, _push("a", 5), "first showing")
    ended = rig.factory.display.frames.remove_frame(
        ConnectionScopedId.compose(_OWNER, "board")
    )
    assert ended
    shown = rig.show(_OWNER, "s1", elements=_text("second showing"))
    assert not isinstance(shown, OpError), shown

    _pushed(rig, _push("a", 1), "first push of the second showing")

    assert _content(rig) == "first push of the second showing"


def test_replay_applied_behind_a_buffered_newer_push_sets_the_held_number() -> None:
    rig = _rig()
    _pushed(rig, _push("a", 2), "held")
    # A replay of push 3 reaches the Hub while push 4 waits in the owner's buffer:
    # the Hub holds 3, so the buffered 4 applies when it is sent.
    _pushed(rig, _push("a", 3), "replay")

    _pushed(rig, _push("a", 4), "buffered newer")

    assert _content(rig) == "buffered newer"


def test_a_replayed_push_does_not_reopen_a_frame_the_user_ended() -> None:
    rig = _rig()
    _pushed(rig, _push("a", 1), "before the end")
    rig.factory.display.frames.remove_frame(ConnectionScopedId.compose(_OWNER, "board"))

    replay = rig.show(_OWNER, "s1", elements=_text("replay"), push=_push("a", 1))

    assert isinstance(replay, OpError)
    assert replay.frame_gone()
    assert not rig.holds_content(_OWNER, "s1")
