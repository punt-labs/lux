"""PushBuffer — the latest scene an owner pushed into each unapplied frame.

The application pushes and forgets. A push that failed because the leg was down, or
that the Hub refused while the frame stayed shown, stays here until a replay after
the next handshake applies it. A newer push for the same frame replaces the entry,
and the Hub's push numbers make a replay that arrives after a newer push a no-op.
"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, Self, final

from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.wire.operations import RenderRequest
    from punt_lux.wire.operations.scene_results import SceneShown

__all__ = ["PushBuffer", "PushSender"]

logger = logging.getLogger(__name__)

type PushSender = Callable[[RenderRequest], SceneShown | OpError]
"""Send one numbered push to the Hub and return its answer."""


@final
class PushBuffer:
    """``frame id → the latest push attempted``, each numbered when it was made."""

    _latest: dict[str, RenderRequest]
    _patch_keys: dict[str, tuple[str, str]]
    _lock: threading.Lock
    __slots__ = ("_latest", "_lock", "_patch_keys")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._latest = {}
        self._patch_keys = {}
        self._lock = threading.Lock()
        return self

    def remember_patch_key(self, frame: str, shown: SceneShown) -> None:
        """Keep the launcher's proof with its owner, shared by its REST clients."""
        with self._lock:
            self._patch_keys[shown.scene_id] = (frame, shown.patch_key)

    def patch_key(self, scene: str) -> str:
        """Return this scene's credential without buffering or replaying a patch."""
        with self._lock:
            held = self._patch_keys.get(scene)
            return held[1] if held else ""

    def window_keys(self, frame: str | None) -> str:
        """Select credentials for the requested frame or an owner-wide clear."""
        with self._lock:
            return ",".join(
                key
                for target, key in self._patch_keys.values()
                if frame is None or target == frame
            )

    def push(self, request: RenderRequest, send: PushSender) -> SceneShown | OpError:
        """Send ``request``; a numbered push is kept as its frame's latest first.

        A request without a push number is a show, which has its own outcome, and
        is sent as it is. A push stays buffered until the Hub gives a final answer;
        an exception from ``send`` leaves it buffered for the replay after the next
        handshake.
        """
        if request.push_number() is None:
            return send(request)
        with self._lock:
            self._latest[request.frame_key()] = request
        result = send(request)
        self.answered(request, result)
        return result

    def absorb(self, other: PushBuffer) -> None:
        """Take over the pushes ``other`` holds for frames this buffer has none for."""
        with other._lock:
            held = dict(other._latest)
            keys = dict(other._patch_keys)
        with self._lock:
            self._latest = held | self._latest
            self._patch_keys = keys | self._patch_keys

    def discard_pending(self, frame_id: str) -> None:
        """Drop stale content but keep the grant needed to finish an owner close."""
        with self._lock:
            self._latest.pop(frame_id, None)

    def forget(self, frame_id: str) -> None:
        """Drop the push held for ``frame_id``: the user ended the frame."""
        with self._lock:
            self._latest.pop(frame_id, None)
            self._patch_keys = {
                scene: grant
                for scene, grant in self._patch_keys.items()
                if grant[0] != frame_id
            }

    def forget_scene(self, scene_id: str) -> None:
        """Drop each held push of ``scene_id``, whatever frame it is held under."""
        with self._lock:
            self._patch_keys.pop(scene_id, None)
            self._latest = {
                frame: push
                for frame, push in self._latest.items()
                if push.scene_id != scene_id
            }

    def forget_all(self) -> None:
        """Drop every held push: the owner removed all its scenes."""
        with self._lock:
            self._latest.clear()
            self._patch_keys.clear()

    def answered(self, push: RenderRequest, result: SceneShown | OpError) -> None:
        """Clear ``push`` once the Hub gave a final answer to it.

        Applied, frame gone (``not_found``) and refused for good are final; a
        refusal that waiting can clear is not. A newer push buffered meanwhile
        stays: only the entry that was sent is cleared.
        """
        if isinstance(result, OpError) and result.may_clear():
            return
        key = push.frame_key()
        with self._lock:
            if self._latest.get(key) is push:
                del self._latest[key]

    def replay(self, send: PushSender) -> None:
        """Send each buffered scene once, with the number it was made under.

        A scene the Hub cannot take yet stays buffered and is sent again after
        the next handshake; a scene it refuses for good is cleared. The Hub being
        unreachable ends the replay: nothing after it could be sent either.
        """
        with self._lock:
            pending = tuple(self._latest.values())
        for push in pending:
            with self._lock:
                # Removed or replaced since the replay began: it is not sent.
                if self._latest.get(push.frame_key()) is not push:
                    continue
            try:
                result = send(push)
            except HubUnavailableError:
                logger.info("replay stopped: luxd is unreachable")
                return
            self.answered(push, result)
