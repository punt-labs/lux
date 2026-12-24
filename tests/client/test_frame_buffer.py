"""The library keeps the latest push per frame until the Hub answers it for good."""

from __future__ import annotations

import contextlib
import itertools
from typing import TYPE_CHECKING

from punt_lux.client.push_buffer import PushBuffer
from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.wire.model.owner_counts import PushNumber
from punt_lux.wire.operations import OpError, RenderRequest, SceneShown

if TYPE_CHECKING:
    from collections.abc import Callable


_COUNTER = itertools.count(1)


def scene(frame: str, content: str, *, numbered: bool = True) -> RenderRequest:
    """A scene for ``frame``: a numbered push, or an unnumbered show."""
    request = RenderRequest.parse(
        {
            "scene_id": f"s-{frame}",
            "elements": [{"kind": "text", "id": "t", "content": content}],
            "frame": {"frame_id": frame},
        }
    )
    assert isinstance(request, RenderRequest)
    if not numbered:
        return request
    return request.pushed(PushNumber(nonce="n", number=next(_COUNTER)))


def contents(request: RenderRequest) -> str:
    return str(request.elements[0]["content"])


def applied(request: RenderRequest) -> SceneShown:
    return SceneShown(scene_id=request.scene_id)


def recording(
    into: list[RenderRequest] | list[str], how: str
) -> Callable[[RenderRequest], SceneShown]:
    """Return a sender that applies every push and notes it in ``into``."""

    def send(push: RenderRequest) -> SceneShown:
        into.append(push if how == "whole" else push.frame_key())  # type: ignore[arg-type]  # list holds what ``how`` names
        return applied(push)

    return send


def refused(*, retryable: bool) -> OpError:
    return OpError(code="rejected", reason="not now", retryable=retryable)


def test_a_show_is_sent_as_it_is_and_never_buffered() -> None:
    buffer = PushBuffer()
    buffer.push(scene("a", "one", numbered=False), lambda _r: refused(retryable=True))
    replayed: list[RenderRequest] = []

    buffer.replay(recording(replayed, "whole"))

    assert replayed == []


def test_forgetting_a_frame_drops_the_push_held_for_it() -> None:
    buffer = PushBuffer()
    buffer.push(scene("a", "one"), lambda _r: refused(retryable=True))
    buffer.push(scene("b", "two"), lambda _r: refused(retryable=True))
    buffer.forget("a")
    replayed: list[str] = []

    buffer.replay(recording(replayed, "frame_key"))

    assert replayed == ["b"]


def test_a_push_the_hub_says_has_no_frame_is_cleared() -> None:
    buffer = PushBuffer()
    gone = OpError(code="not_found", reason="the frame holds no content")
    buffer.push(scene("a", "one"), lambda _r: gone)
    replayed: list[str] = []

    buffer.replay(recording(replayed, "frame_key"))

    assert replayed == []


def test_an_applied_push_leaves_nothing_to_replay() -> None:
    buffer = PushBuffer()
    buffer.push(scene("a", "one"), applied)
    replayed: list[RenderRequest] = []

    buffer.replay(recording(replayed, "whole"))

    assert replayed == []


def test_a_lost_reply_never_replays_an_uncertain_push() -> None:
    buffer = PushBuffer()
    replayed: list[RenderRequest] = []

    def lost(_push: RenderRequest) -> SceneShown:
        raise HubUnavailableError("reply lost") from TimeoutError()

    with contextlib.suppress(HubUnavailableError):
        buffer.push(scene("a", "one"), lost)
    buffer.push(scene("b", "two"), lambda _p: refused(retryable=True))
    buffer.replay(lost)
    buffer.replay(recording(replayed, "whole"))
    assert replayed == []


def test_reconnect_during_a_send_never_duplicates_the_inflight_push() -> None:
    buffer = PushBuffer()
    replayed: list[RenderRequest] = []

    def pending(push: RenderRequest) -> SceneShown:
        buffer.replay(recording(replayed, "whole"))
        return applied(push)

    buffer.push(scene("a", "one"), pending)
    buffer.push(scene("b", "two"), lambda _p: refused(retryable=True))
    buffer.replay(pending)
    assert replayed == []


def test_retryable_timeout_does_not_establish_non_delivery() -> None:
    buffer = PushBuffer()
    timeout = OpError(code="timeout", reason="late reply", retryable=True)
    buffer.push(scene("a", "one"), lambda _push: timeout)
    replayed: list[RenderRequest] = []
    buffer.replay(recording(replayed, "whole"))
    assert replayed == []


def test_a_push_that_never_reached_the_hub_is_replayed_with_its_number() -> None:
    buffer = PushBuffer()

    def down(push: RenderRequest) -> SceneShown:
        raise HubUnavailableError("luxd is down") from ConnectionRefusedError()

    with contextlib.suppress(HubUnavailableError):
        buffer.push(scene("a", "one"), down)
    replayed: list[RenderRequest] = []

    buffer.replay(recording(replayed, "whole"))

    assert [contents(p) for p in replayed] == ["one"]
    assert all(p.push_number() is not None for p in replayed)


def test_replay_arriving_after_newer_push_does_not_overwrite_it() -> None:
    buffer = PushBuffer()

    def down(push: RenderRequest) -> SceneShown:
        raise HubUnavailableError("luxd is down") from ConnectionRefusedError()

    with contextlib.suppress(HubUnavailableError):
        buffer.push(scene("a", "old"), down)

    def replay_while_app_pushes(push: RenderRequest) -> OpError:
        # The application pushes again while the replay is in flight, and the Hub
        # refuses that newer scene retryably, so it is buffered.
        buffer.push(scene("a", "new"), lambda _p: refused(retryable=True))
        return refused(retryable=False)

    buffer.replay(replay_while_app_pushes)
    left: list[RenderRequest] = []
    buffer.replay(recording(left, "whole"))

    assert [contents(p) for p in left] == ["new"]


def test_a_final_refusal_clears_the_entry_and_a_retryable_one_keeps_it() -> None:
    buffer = PushBuffer()
    buffer.push(scene("gone", "x"), lambda _p: refused(retryable=False))
    buffer.push(scene("later", "y"), lambda _p: refused(retryable=True))
    replayed: list[str] = []

    buffer.replay(recording(replayed, "frame_key"))

    assert replayed == ["later"]


def test_an_unreachable_hub_ends_the_replay_and_keeps_every_entry() -> None:
    buffer = PushBuffer()
    buffer.push(scene("a", "x"), lambda _p: refused(retryable=True))
    buffer.push(scene("b", "y"), lambda _p: refused(retryable=True))

    def down(push: RenderRequest) -> SceneShown:
        raise HubUnavailableError("luxd is down") from ConnectionRefusedError()

    buffer.replay(down)
    replayed: list[str] = []
    buffer.replay(recording(replayed, "frame_key"))

    assert sorted(replayed) == ["a", "b"]
