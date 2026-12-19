"""The library keeps the latest push per frame until the Hub answers it for good."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

from punt_lux.client.push_buffer import PushBuffer
from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.wire.operations import OpError, RenderRequest, SceneShown

if TYPE_CHECKING:
    from collections.abc import Callable


def scene(frame: str, content: str) -> RenderRequest:
    request = RenderRequest.parse(
        {
            "scene_id": f"s-{frame}",
            "elements": [{"kind": "text", "id": "t", "content": content}],
            "frame": {"frame_id": frame},
        }
    )
    assert isinstance(request, RenderRequest)
    return request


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


def numbers(requests: list[RenderRequest]) -> list[int]:
    numbered = (r.push_number() for r in requests)
    return [n.number for n in numbered if n is not None]


def test_every_push_is_numbered_in_the_order_it_was_made() -> None:
    buffer = PushBuffer()
    sent: list[RenderRequest] = []

    def send(push: RenderRequest) -> SceneShown:
        sent.append(push)
        return applied(push)

    buffer.push(scene("a", "one"), send)
    buffer.push(scene("b", "two"), send)

    assert numbers(sent) == [1, 2]


def test_an_applied_push_leaves_nothing_to_replay() -> None:
    buffer = PushBuffer()
    buffer.push(scene("a", "one"), applied)
    replayed: list[RenderRequest] = []

    buffer.replay(recording(replayed, "whole"))

    assert replayed == []


def test_a_push_that_never_reached_the_hub_is_replayed_with_its_number() -> None:
    buffer = PushBuffer()

    def down(push: RenderRequest) -> SceneShown:
        raise HubUnavailableError("luxd is down")

    with contextlib.suppress(HubUnavailableError):
        buffer.push(scene("a", "one"), down)
    replayed: list[RenderRequest] = []

    buffer.replay(recording(replayed, "whole"))

    assert [
        (contents(p), n) for p, n in zip(replayed, numbers(replayed), strict=True)
    ] == [("one", 1)]


def test_replay_arriving_after_newer_push_does_not_overwrite_it() -> None:
    buffer = PushBuffer()

    def down(push: RenderRequest) -> SceneShown:
        raise HubUnavailableError("luxd is down")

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
        raise HubUnavailableError("luxd is down")

    buffer.replay(down)
    replayed: list[str] = []
    buffer.replay(recording(replayed, "frame_key"))

    assert sorted(replayed) == ["a", "b"]
