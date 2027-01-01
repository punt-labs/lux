"""The private REST transport :class:`LuxClient` composes -- never imported by name.

:class:`_RestTransport` speaks luxd's REST surface: it locates luxd's port,
speaks the operations request/result models over HTTP, and never touches the
display socket. It stamps the caller's ``X-Lux-Client-*`` identity headers on
every request, so each installed scene is attributed to the caller's repository;
:class:`HttpCall` builds the request and :class:`RestReply` reads the reply. An
unreachable luxd raises :class:`HubUnavailableError`; a reachable Hub's refusal
returns a typed :class:`OpError`.

This module's leading underscore is the encapsulation boundary: no
``__init__.py`` re-exports ``_RestTransport``, so the only way to reach it is an
explicit ``from punt_lux.client._rest_transport import _RestTransport`` --
visibly wrong at review time. Every consumer reaches this class through
:class:`~punt_lux.client.facade.LuxClient`'s accessors or its ``sync`` property.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Self, TypedDict, Unpack, final
from urllib.parse import quote, urlencode

from punt_lux.client._link_reply import LinkReply
from punt_lux.client._rest_display import _DisplayRestOps
from punt_lux.client._rest_scenes import _SceneRestOps
from punt_lux.client.cli_identity import CliIdentity
from punt_lux.client.hub_client import LuxHubClient
from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_loopback import LoopbackTransport
from punt_lux.client.rest_reply import RestReply
from punt_lux.client.rest_transport import HttpTransport
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations import (
    ClientList,
    Identified,
    MenuList,
    Ok,
    OpError,
    Pong,
    RecentErrors,
    RecentEvents,
    RenderRequest,
    RenderTableRequest,
    SceneShown,
)
from punt_lux.wire.operations.callback_fields import CallbackFields
from punt_lux.wire.operations.callbacks import (
    RegisterCallbackRequest,
    UnregisterCallbackRequest,
)
from punt_lux.wire.operations.frame_end import FrameEndResult
from punt_lux.wire.operations.room_status import RoomStatus

if TYPE_CHECKING:
    from punt_lux.client.end_server import EndServer
    from punt_lux.client.hub_client import CallbackHandler, ConnectHandler, EventHandler
    from punt_lux.client.request_server import RequestHandler
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.operations import (
        Cleared,
        DisplayInfo,
        DisplayModeState,
        DisplayStateSnapshot,
        InspectScope,
        SceneInspection,
        SceneList,
        Scope,
        Screenshot,
        SetMenuRequest,
        ThemeState,
        UpdateRequest,
        WindowSettings,
    )
    from punt_lux.wire.operations.display_link import DisplayLinkState
    from punt_lux.wire.operations.room_frames import FrameInspection, RoomFrames

__all__ = ["_RestTransport"]


class _MenuOptions(TypedDict, total=False):
    """Optional keyword-only placement fields for a callback menu entry."""

    leading: bool
    folder: str
    project: str


def _can_end(ends: EndServer | None) -> bool:
    """Return whether ``ends`` is a server with a handler to end a frame with."""
    return ends is not None and ends.serves_ends()


def _require_served(request: object, ends: EndServer | None) -> None:
    """Refuse an ``owner``-ended frame when no end handler was given to ``listener``."""
    frame = getattr(request, "frame", None)
    if frame is not None:
        frame.require_served(served=_can_end(ends))


@final
class _RestTransport:
    """The REST transport :class:`~punt_lux.client.facade.LuxClient` composes.

    A downstream app (vox, a headless tool) reaches the Hub through
    ``LuxClient``, never through this class by name. A daemon or app builds
    ``LuxClient`` with :meth:`for_identity`, declaring an EXPLICIT identity --
    who it is, an ``app`` named for the service, not where it happened to run.
    A ``lux`` command uses :meth:`connect`, which derives a ``cli`` identity
    from its working context.
    """

    _transport: HttpTransport
    _identity: ClientIdentity
    _headers: dict[str, str]
    _scenes: _SceneRestOps
    _display: _DisplayRestOps
    _ends: EndServer | None
    __slots__ = (
        "_display",
        "_ends",
        "_headers",
        "_identity",
        "_scenes",
        "_transport",
    )

    def __new__(
        cls,
        transport: HttpTransport,
        identity: ClientIdentity,
        ends: EndServer | None = None,
        origin: TerminalOrigin | None = None,  # None: it acts for no terminal
    ) -> Self:
        self = super().__new__(cls)
        self._transport = transport
        self._identity = identity
        self._headers = ClientHeaders.of_process(identity, os.environ)
        if origin is not None:
            self._headers |= origin.to_headers()
        self._scenes = _SceneRestOps(transport, self._headers)
        self._display = _DisplayRestOps(transport, self._headers)
        self._ends = ends
        if ends is not None:
            ends.replay_through(self._scenes)
        return self

    @property
    def identity(self) -> ClientIdentity:
        """Return the identity used to create this connection's headers."""
        return self._identity

    @property
    def http(self) -> HttpTransport:
        """Return the HTTP transport every request goes through."""
        return self._transport

    @property
    def headers(self) -> dict[str, str]:
        """Return the identity headers stamped on every request."""
        return self._headers

    @classmethod
    def connect(cls, *, timeout: float = 2.0) -> Self:
        """Build a CLI client with an identity derived from context.

        A daemon/app must use :meth:`for_identity` instead, so it is attributed to
        itself.
        """
        return cls.for_identity(CliIdentity.resolve(), timeout=timeout)

    @classmethod
    def for_identity(
        cls,
        identity: ClientIdentity,
        *,
        timeout: float = 2.0,
        ends: EndServer | None = None,
        origin: TerminalOrigin | None = None,  # None: it acts for no terminal
    ) -> Self:
        """Build a client declaring an EXPLICIT ``identity``, or raise if luxd is down.

        The daemon/app path: a long-lived service names itself rather than
        deriving a ``cli`` identity from its working directory. One built here
        also seeds :meth:`listener`, so both legs share one identity.
        """
        return cls(LoopbackTransport.published(timeout), identity, ends, origin)

    def listener(
        self,
        *,
        on_callback: CallbackHandler,
        on_event: EventHandler,
        on_connect: ConnectHandler | None = None,
        on_request: RequestHandler | None = None,
        ends: EndServer | None = None,
    ) -> LuxHubClient:
        """Build a persistent listen client sharing this client's identity.

        Scene pushes stay on this REST client; the returned client holds the
        WebSocket listen connection, so a callback registered here over REST
        is delivered on its stream. Pass ``on_connect`` to re-register those
        callbacks after every handshake -- reconnect restores subscriptions
        but not lease-expired callbacks.
        """
        if ends is not None:
            self._ends = ends
            ends.replay_through(self._scenes)
        return LuxHubClient.connect(
            self._identity,
            origin=TerminalOrigin.from_headers(self._headers),
            on_callback=on_callback,
            on_event=on_event,
            on_connect=on_connect,
            on_request=on_request,
            ends=self._ends,
        )

    def render(
        self, request: RenderRequest | OpError, *, scope: Scope | None = None
    ) -> SceneShown | OpError:
        """Install a whole scene through ``PUT /scenes/{scene_id}``.

        ``scope`` satisfies :class:`~punt_lux.wire.ops.SceneOps`'s call
        signature -- unused over REST, which composes scope from headers.

        Raises:
            ProgrammerError: the scene's frame is ``owner``-ended and this client
                was built without an end handler.
        """
        _require_served(request, self._ends)
        if self._ends is None or isinstance(request, OpError):
            return self._scenes.render(request, scope=scope)
        sent = self._ends.stamped(request)
        if isinstance(sent, RenderRequest) and sent.push_number() is None:
            return self._ends.show(sent, self._scenes.render)
        shown = self._scenes.render(sent, scope=scope)
        self._ends.note_shown(sent, shown)
        return shown

    def render_table(
        self, request: RenderTableRequest | OpError, *, scope: Scope | None = None
    ) -> SceneShown | OpError:
        """Install a composed table scene through ``PUT /scenes/{scene_id}/table``."""
        _require_served(request, self._ends)
        if self._ends is None or isinstance(request, OpError):
            return self._scenes.render_table(request, scope=scope)
        return self._ends.show(request, self._scenes.render_table)

    def register_callback(
        self,
        callback_id: str,
        label: str,
        frame_id: str | None = None,
        shortcut: str = "",
        **options: Unpack[_MenuOptions],
    ) -> Ok | OpError:
        """Register a menu callback through ``POST /menus/callbacks``.

        Clicks on it arrive over this identity's :meth:`listener` stream. A
        malformed id/label is an ``OpError`` with no round-trip; ``frame_id``
        is applet-only -- see :meth:`CallbackAccessor.register`.
        """
        request = RegisterCallbackRequest.parse(
            CallbackFields(callback_id, label, frame_id, shortcut, **options)
        )
        if isinstance(request, OpError):
            return request
        # Noted before the call: a registration that fails late may still land.
        if self._ends is not None:
            self._ends.note_entry(callback_id, frame_id)
        call = HttpCall.post("/menus/callbacks", request, self._headers)
        return RestReply(self._transport.request(call)).read(Ok)

    def unregister_callback(self, callback_id: str) -> Ok | OpError:
        """Withdraw a menu callback through ``POST /menus/callbacks/unregister``."""
        request = UnregisterCallbackRequest.parse(callback_id)
        if isinstance(request, OpError):
            return request
        call = HttpCall.post("/menus/callbacks/unregister", request, self._headers)
        withdrawn = RestReply(self._transport.request(call)).read(Ok)
        if self._ends is not None and not isinstance(withdrawn, OpError):
            self._ends.note_entry(callback_id, None)
        return withdrawn

    def ping(self, wait: float | None = None) -> Pong | OpError:
        """Round-trip a display ping through ``GET /display/ping``.

        ``None`` uses the standing display-leg budget instead of a caller value.
        """
        suffix = f"?{urlencode({'timeout': wait})}" if wait is not None else ""
        call = HttpCall.read(f"/display/ping{suffix}", self._headers)
        return RestReply(self._transport.request(call)).read(Pong)

    def update(
        self, scene_id: str, request: UpdateRequest | OpError, *, scope: Scope
    ) -> SceneShown | OpError:
        """Apply a patch batch through ``PATCH /scenes/{scene_id}``."""
        return self._scenes.update(scene_id, request, scope=scope)

    def clear(self, *, scope: Scope) -> Cleared | OpError:
        """Clear every scene this identity owns through ``DELETE /scenes``."""
        cleared = self._scenes.clear(scope=scope)
        if self._ends is not None and not self._scenes.closing():
            self._ends.note_cleared_all(cleared)
        return cleared

    def clear_scene(self, scene_id: str, *, scope: Scope) -> Cleared | OpError:
        """Clear one scene through ``DELETE /scenes/{scene_id}``."""
        cleared = self._scenes.clear_scene(scope=scope, scene_id=scene_id)
        if self._ends is not None and not self._scenes.closing():
            self._ends.note_scene_cleared(scene_id, cleared)
        return cleared

    def list_scenes(self) -> SceneList | OpError:
        """List every live scene and frame through ``GET /scenes``."""
        return self._scenes.list_scenes()

    def inspect_scene(
        self, scene_id: str, *, scope: Scope, facts: InspectScope
    ) -> SceneInspection | OpError:
        """Return the caller's own scene tree through ``GET /scenes/{scene_id}``."""
        return self._scenes.inspect_scene(scene_id, scope=scope, facts=facts)

    def room_status(self, *, scope: Scope) -> RoomStatus | OpError:
        """Read the requesting terminal's membership through the Hub."""
        del scope
        call = HttpCall.read("/room", self._headers)
        return RestReply(self._transport.request(call)).read(RoomStatus)

    def list_clients(self) -> ClientList | OpError:
        """List the Hub's sessions and their scopes through ``GET /clients``.

        A REST round trip can fail where the in-process facade cannot;
        ``OpError`` lets every caller handle both through one envelope.
        """
        call = HttpCall.read("/clients", self._headers)
        return RestReply(self._transport.request(call)).read(ClientList)

    def remove_frame(self, frame_id: str, *, scope: Scope) -> Ok | OpError:
        """Remove the caller's frame via ``POST /display/frames/{id}/remove``."""
        del scope  # REST composes scope from headers, same as identify()
        segment = quote(frame_id, safe="")
        call = HttpCall.command(
            f"/display/frames/{segment}/remove",
            self._scenes.removal_headers(self._scenes.window_headers(frame_id)),
        )
        removed = RestReply(self._transport.request(call)).read(Ok)
        if self._ends is not None and not self._scenes.closing():
            self._ends.note_removed(frame_id, removed)
        return removed

    def end_frame(self, frame_id: str, *, scope: Scope) -> FrameEndResult | OpError:
        """End the frame via ``POST /display/frames/{id}/end``."""
        del scope  # REST composes scope from headers, same as identify()
        segment = quote(frame_id, safe="")
        call = HttpCall.command(
            f"/display/frames/{segment}/end",
            self._scenes.removal_headers(self._scenes.window_headers(frame_id)),
        )
        return RestReply(self._transport.request(call)).read(FrameEndResult)

    def show_outcome(
        self, nonce: str, number: int, *, scope: Scope
    ) -> dict[str, object] | OpError:
        """Read a show's outcome via ``POST /display/shows/{nonce}/{n}/outcome``."""
        del scope  # REST composes scope from headers, same as identify()
        path = f"/display/shows/{quote(nonce, safe='')}/{number}/outcome"
        call = HttpCall.command(path, self._headers)
        return RestReply(self._transport.request(call)).read_json()

    def list_frames(self, *, scope: Scope) -> RoomFrames | OpError:
        """List frames in this client's current Room."""
        del scope
        return self._scenes.list_frames()

    def inspect_frame(
        self, frame_id: str, *, scope: Scope
    ) -> FrameInspection | OpError:
        """Inspect one output without requesting Display data."""
        del scope
        return self._scenes.inspect_frame(frame_id)

    def list_menus(self) -> MenuList | OpError:
        """Return the Hub-authoritative menu bar through ``GET /menus``.

        Unlike the in-process facade, a REST round trip can fail (stale port,
        unreachable Hub); ``OpError`` lets every caller handle it uniformly.
        """
        call = HttpCall.read("/menus", self._headers)
        return RestReply(self._transport.request(call)).read(MenuList)

    def get_link(self) -> DisplayLinkState | OpError:
        """Return the Hub's observed link state through ``GET /display/link``."""
        call = HttpCall.read("/display/link", self._headers)
        return LinkReply.read(self._transport.request(call))

    def set_menu(
        self, request: SetMenuRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Replace the Hub-owned menu bar through ``PUT /menus``.

        ``scope`` satisfies :class:`~punt_lux.wire.ops.MenuOps`'s call
        signature -- unused over REST, which composes scope from headers.
        """
        del scope  # REST composes scope from headers, same as identify()
        if isinstance(request, OpError):
            return request
        call = HttpCall.write("/menus", request, self._headers)
        return RestReply(self._transport.request(call)).read(Ok)

    def get_display_info(self) -> DisplayInfo | OpError:
        """Return the display's backend/geometry through ``GET /display``."""
        return self._display.get_display_info()

    def get_display_state(self, *, scope: Scope) -> DisplayStateSnapshot | OpError:
        """Return the caller's widget/frame state through ``GET /display/state``."""
        del scope  # REST composes scope from headers, same as identify()
        return self._display.get_display_state()

    def get_theme(self) -> ThemeState | OpError:
        """Return the active theme through ``GET /display/theme``."""
        return self._display.get_theme()

    def get_window_settings(self) -> WindowSettings | OpError:
        """Return the window's settings through ``GET /display/window``."""
        return self._display.get_window_settings()

    def read_display_mode(self, repo: str) -> DisplayModeState | OpError:
        """Read a project's display mode through ``GET /display-mode``."""
        return self._display.read_display_mode(repo)

    def screenshot(self) -> Screenshot | OpError:
        """Capture the display framebuffer through ``GET /display/screenshot``."""
        return self._display.screenshot()

    def identify(
        self, declaration: dict[str, object], *, scope: object
    ) -> Identified | OpError:
        """Confirm this client's declared identity, with no network round trip.

        REST has no identify endpoint -- every request already carries these
        ``X-Lux-Client-*`` headers, so this just validates ``declaration``
        against the client's own identity.
        """
        del scope  # unused: REST composes scope from headers on every request
        parsed = type(self._identity).model_validate(
            {**declaration, "kind": declaration.get("kind", self._identity.kind)}
        )
        mismatch = OpError(
            code="invalid_request",
            reason="declared identity does not match this REST client's headers",
        )
        return (
            Identified(identity=self._identity)
            if parsed == self._identity
            else mismatch
        )

    def list_recent_events(self, count: int) -> RecentEvents | OpError:
        """Return recent interactions through ``GET /events``."""
        query = urlencode({"count": count})
        call = HttpCall.read(f"/events?{query}", self._headers)
        return RestReply(self._transport.request(call)).read(RecentEvents)

    def list_errors(self, count: int) -> RecentErrors | OpError:
        """Return recent errors through ``GET /errors``."""
        query = urlencode({"count": count})
        call = HttpCall.read(f"/errors?{query}", self._headers)
        return RestReply(self._transport.request(call)).read(RecentErrors)
