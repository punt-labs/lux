"""The scene-family wire methods :class:`_RestTransport` composes and delegates to.

Splits the largest cohesive cluster of REST verbs -- scene install, patch,
clear, list, inspect, and the table composite -- out of
``_rest_transport.py`` so that module stays under its size target. Both classes
share one :class:`~punt_lux.client.rest_transport.HttpTransport` and one identity
header set; :class:`_SceneRestOps` never constructs its own.

Every write method accepts (and ignores) a ``scope`` keyword to satisfy
:class:`~punt_lux.wire.ops.SceneOps`'s call signature -- the
in-process ``Operations`` facade that Protocol also serves needs the caller's
scope explicitly, but a REST request already composes its scope from the
``X-Lux-Client-*`` headers stamped on every call (``RestCaller.resolve``), so
the parameter here is structural conformance only.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final
from urllib.parse import quote, urlencode

from punt_lux.client.end_leg import OwnerClose
from punt_lux.client.push_buffer import PushBuffer
from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_reply import RestReply
from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.client.show_inquiry import ShowInquiry
from punt_lux.client.window_launch import WindowLaunch
from punt_lux.wire.operations import (
    Cleared,
    OpError,
    RenderRequest,
    RenderTableRequest,
    SceneInspection,
    SceneList,
    SceneShown,
    UpdateRequest,
)
from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrames

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.client.push_replay import PushReplay
    from punt_lux.client.rest_transport import HttpTransport
    from punt_lux.wire.operations import InspectScope, Scope

__all__ = ["_SceneRestOps"]


@final
class _SceneRestOps:
    """Wraps the ``/scenes`` REST routes under one shared transport and headers."""

    _transport: HttpTransport
    _headers: dict[str, str]
    _pushes: PushBuffer
    __slots__ = ("_headers", "_pushes", "_transport")

    def __new__(cls, transport: HttpTransport, headers: dict[str, str]) -> Self:
        self = super().__new__(cls)
        self._transport = transport
        self._headers = headers
        self._pushes = PushBuffer()
        return self

    def render(
        self, request: RenderRequest | OpError, *, scope: Scope | None = None
    ) -> SceneShown | OpError:
        """Install a whole scene through ``PUT /scenes/{scene_id}``.

        A numbered push is kept until the Hub answers it for good, so
        :meth:`replay` can send it again. A show whose reply never came is settled
        by asking the Hub what became of its request id.
        """
        del scope  # REST composes scope from headers, not this parameter
        if isinstance(request, OpError):
            return request
        return self._pushes.push(request, self._write)

    def replay(
        self, shown: Callable[[RenderRequest, SceneShown | OpError], None]
    ) -> None:
        """Send each push the Hub has not applied again; ``shown`` hears each answer."""

        def send(push: RenderRequest) -> SceneShown | OpError:
            result = self._write(push)
            shown(push, result)
            return result

        self._pushes.replay(send)

    def share(self, pushes: PushBuffer) -> None:
        """Keep unapplied pushes in ``pushes``, which outlives this client."""
        pushes.absorb(self._pushes)
        self._pushes = pushes

    def bequeath(self, heir: PushReplay) -> None:
        """Give ``heir`` this client's buffer, which both then share."""
        heir.share(self._pushes)

    def discard_pending(self, frame_id: str) -> None:
        """Discard the buffered push while the current showing may still exist."""
        self._pushes.discard_pending(frame_id)

    def forget(self, frame_id: str) -> None:
        """Drop the push held for ``frame_id``: its content was ended or removed."""
        self._pushes.forget(frame_id)

    def forget_scene(self, scene_id: str) -> None:
        """Drop the push held for ``scene_id``: the owner cleared that scene."""
        self._pushes.forget_scene(scene_id)

    def forget_all(self) -> None:
        """Drop every held push."""
        self._pushes.forget_all()

    def window_headers(self, frame: str | None) -> dict[str, str]:
        """Send only the proofs for the windows being changed."""
        keys = self._pushes.window_keys(frame)
        return {**self._headers, "X-Lux-Window-Key": keys} if keys else self._headers

    def _scene_headers(self, scene: str) -> dict[str, str]:
        key = self._pushes.patch_key(scene)
        return {**self._headers, "X-Lux-Window-Key": key} if key else self._headers

    @staticmethod
    def closing() -> bool:
        """Leave a handler's credential cleanup to EndServer at completion."""
        return OwnerClose.current() is not None

    @staticmethod
    def removal_headers(headers: dict[str, str]) -> dict[str, str]:
        """Attach the condition without modifying shared client headers."""
        close = OwnerClose.current()
        return headers if close is None else headers | close.to_headers()

    def _write(self, request: RenderRequest) -> SceneShown | OpError:
        """Send ``request`` through ``PUT /scenes/{scene_id}``."""
        path = self._path(request.scene_id)
        if isinstance(path, OpError):
            return path
        call = HttpCall.write(
            path,
            request,
            WindowLaunch.current().headers(self._scene_headers(request.scene_id)),
        )
        try:
            return self._send(call, request.frame_key())
        except HubUnavailableError as stall:
            inquiry = ShowInquiry(self._transport, self._headers)
            return inquiry.resolve(request, stall)

    def render_table(
        self, request: RenderTableRequest | OpError, *, scope: Scope | None = None
    ) -> SceneShown | OpError:
        """Install a composed table scene through ``PUT /scenes/{scene_id}/table``."""
        del scope
        if isinstance(request, OpError):
            return request
        path = self._path(request.scene_id)
        if isinstance(path, OpError):
            return path
        headers = WindowLaunch.current().headers(self._scene_headers(request.scene_id))
        frame = (
            request.frame.frame_id_for(request.scene_id)
            if request.frame
            else request.scene_id
        )
        return self._send(HttpCall.write(f"{path}/table", request, headers), frame)

    def update(
        self, scene_id: str, request: UpdateRequest | OpError, *, scope: Scope
    ) -> SceneShown | OpError:
        """Apply a patch batch through ``PATCH /scenes/{scene_id}``."""
        del scope
        if isinstance(request, OpError):
            return request
        path = self._path(scene_id)
        if isinstance(path, OpError):
            return path
        if not request.patch_key and (key := self._pushes.patch_key(scene_id)):
            request = request.model_copy(update={"patch_key": key})
        return self._send(HttpCall.patch(path, request, self._headers))

    def clear(self, *, scope: Scope) -> Cleared | OpError:
        """Clear every scene this identity owns through ``DELETE /scenes``."""
        del scope
        headers = self.removal_headers(self.window_headers(None))
        call = HttpCall.delete("/scenes", headers)
        return RestReply(self._transport.request(call)).read(Cleared)

    def clear_scene(self, *, scope: Scope, scene_id: str) -> Cleared | OpError:
        """Clear one scene through ``DELETE /scenes/{scene_id}``."""
        del scope
        path = self._path(scene_id)
        if isinstance(path, OpError):
            return path
        headers = self.removal_headers(self._scene_headers(scene_id))
        call = HttpCall.delete(path, headers)
        return RestReply(self._transport.request(call)).read(Cleared)

    def list_frames(self) -> RoomFrames | OpError:
        """Read current Room output summaries over HTTP."""
        call = HttpCall.read("/frames", self._headers)
        return RestReply(self._transport.request(call)).read(RoomFrames)

    def inspect_frame(self, frame_id: str) -> FrameInspection | OpError:
        """Read an output's ordered scenes over HTTP."""
        call = HttpCall.read(f"/frames/{quote(frame_id, safe='')}", self._headers)
        return RestReply(self._transport.request(call)).read(FrameInspection)

    def list_scenes(self) -> SceneList | OpError:
        """List every live scene and frame through ``GET /scenes``.

        The in-process ``Operations`` facade never fails this read, but a REST
        round trip can (stale port, unreachable Hub, unexpected response) --
        returning the ``OpError`` instead of raising lets every caller handle
        it through the shared command envelope rather than crashing.
        """
        call = HttpCall.read("/scenes", self._headers)
        return RestReply(self._transport.request(call)).read(SceneList)

    def inspect_scene(
        self, scene_id: str, *, scope: Scope, facts: InspectScope
    ) -> SceneInspection | OpError:
        """Return the caller's own scene tree through ``GET /scenes/{scene_id}``."""
        del scope
        path = self._path(scene_id)
        if isinstance(path, OpError):
            return path
        query = urlencode({"want_geometry": facts.want_geometry})
        call = HttpCall.read(f"{path}?{query}", self._headers)
        return RestReply(self._transport.request(call)).read(SceneInspection)

    @staticmethod
    def _path(scene_id: str) -> str | OpError:
        """Return the route of one scene, or the refusal of a blank id."""
        # An empty id would turn DELETE /scenes/{id} into DELETE /scenes: all of them.
        if not scene_id.strip():
            return OpError(code="invalid_request", reason="scene id must not be empty")
        return f"/scenes/{quote(scene_id, safe='')}"

    def _send(self, call: HttpCall, frame: str = "") -> SceneShown | OpError:
        """Send a scene-write call and read its reply as a ``SceneShown`` or error."""
        result = RestReply(self._transport.request(call)).read(SceneShown)
        if isinstance(result, SceneShown) and result.patch_key:
            if frame and "X-Lux-Launch" in call.headers:
                self._pushes.remember_patch_key(frame, result)
            return result.model_copy(update={"patch_key": ""})
        return result
