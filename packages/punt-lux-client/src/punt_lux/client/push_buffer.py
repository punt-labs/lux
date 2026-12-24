"""PushBuffer — the latest scene an owner pushed into each unapplied frame.

A refused connection or an explicit temporary refusal permits a retry. A write
in flight or one with a missing reply may already have applied; neither is safe
to send again. A newer push for the same frame replaces the earlier attempt.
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
    _ready: set[str]
    _lock: threading.Lock
    __slots__ = ("_latest", "_lock", "_ready")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._latest = {}
        self._ready = set()
        self._lock = threading.Lock()
        return self

    def push(self, request: RenderRequest, send: PushSender) -> SceneShown | OpError:
        """Send ``request``; a numbered push is kept as its frame's latest first.

        A request without a push number is a show, which has its own outcome, and
        is sent as it is. A numbered push starts in flight, ineligible for replay.
        """
        if request.push_number() is None:
            return send(request)
        key = request.frame_key()
        with self._lock:
            self._ready.discard(key)
            self._latest[key] = request
        return self._send(request, send)

    def forget(self, frame_id: str) -> None:
        """Drop the push held for ``frame_id``: the user ended the frame."""
        with self._lock:
            self._ready.discard(frame_id)
            self._latest.pop(frame_id, None)

    def _send(self, push: RenderRequest, send: PushSender) -> SceneShown | OpError:
        """Requeue only a definite non-delivery; a failed inquiry proves nothing."""
        retry = False
        try:
            result = send(push)
            retry = self._refused(result)
            return result
        except HubUnavailableError as error:
            retry = self._unsent(push, error)
            raise
        finally:
            with self._lock:
                if self._latest.get(push.frame_key()) is push:
                    self._finish(push.frame_key(), retry=retry)

    @staticmethod
    def _refused(result: SceneShown | OpError) -> bool:
        """Retry only an explicit refusal, never a timeout or ambiguous fault."""
        return (
            isinstance(result, OpError)
            and result.code in {"rejected", "push_required"}
            and result.may_clear()
        )

    @staticmethod
    def _unsent(push: RenderRequest, error: HubUnavailableError) -> bool:
        """Only a refused initial connection proves no write reached the Hub."""
        if push.show_request() is None and isinstance(
            error.__cause__, ConnectionRefusedError
        ):
            return True
        logger.warning("Scene push outcome unknown; skipping automatic replay")
        return False

    def _finish(self, key: str, *, retry: bool) -> None:
        """Settle the current attempt under the buffer lock."""
        if retry:
            self._ready.add(key)
        else:
            del self._latest[key]

    def _claim(self, push: RenderRequest) -> bool:
        """Reserve a pending retry only if the snapshot is still current."""
        key = push.frame_key()
        with self._lock:
            if self._latest.get(key) is not push or key not in self._ready:
                return False
            self._ready.remove(key)
            return True

    def replay(self, send: PushSender) -> None:
        """Send each buffered scene once, with the number it was made under.

        A scene the Hub cannot take yet stays buffered and is sent again after
        the next handshake; a scene it refuses for good is cleared. The Hub being
        unreachable ends the replay: nothing after it could be sent either.
        """
        with self._lock:
            pending = tuple(self._latest.values())
        for push in pending:
            if not self._claim(push):
                continue
            try:
                self._send(push, send)
            except HubUnavailableError:
                logger.info("replay stopped: luxd is unreachable")
                return
