"""RestCaller — resolve each REST request's identity and owning scope.

A REST request declares who it is in ``X-Lux-Client-*`` headers; this resolver
turns that declaration into the :class:`~punt_lux.wire.model.scope.Scope` the
request's writes own. An identified request records its identity against a
connection derived deterministically from that identity, so the same caller owns
the same scenes across requests. A request that carries no identity is refused
with the ``identification_required`` challenge — a write owns UI, and only a named
caller may. Room reads validate attribution without creating an ownership lease.

Identity attribution goes through :data:`session_identify_command` for parity
with the MCP surface: adding an audit or invariant check to the command fires
on both surfaces, never one. A read route that took no scope resolves to
:data:`ANONYMOUS_REST` — honestly labelled as an anonymous caller rather than
pretending to be luxd — so a command's ``ctx.identity`` is never a stale global.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Annotated, Final, Self, cast, final

from fastapi import Depends, HTTPException
from starlette.requests import Request

from punt_lux.commands import (
    Ctx as CommandCtx,
    SessionOps,
    session_identify as session_identify_command,
)
from punt_lux.kernel.client_host import ClientHost
from punt_lux.kernel.connection_identity import ConnectionSeed
from punt_lux.operations.identity import IdentityOperations
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.identity_headers import ClientHeaders
from punt_lux.wire.model.messages.end_notices import OwedEnd
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin

if TYPE_CHECKING:
    from punt_lux.operations import Operations
    from punt_lux.rest.status import HttpErrorMap
    from punt_lux.wire.operations import Identified, OpError

__all__ = [
    "ANONYMOUS_REST",
    "CallerIdentity",
    "OwningScope",
    "RestCaller",
    "WritingIdentity",
]

# The honestly-labelled fallback identity a read route with no declaration gets.
# Reads take no scope, so a command whose Ctx wraps this identity never attributes
# a write to it -- the label surfaces plainly in introspection instead.
ANONYMOUS_REST: Final = ClientIdentity(kind="cli", name="rest-anonymous")


_CHALLENGE_REASON: Final = "declare an identity to own the writes this request makes"


@final
class RestCaller:
    """Resolve one REST request's owning scope from its ``X-Lux-Client-*`` headers."""

    _ops: Operations
    _errors: HttpErrorMap
    __slots__ = ("_errors", "_ops")

    def __new__(cls, ops: Operations, errors: HttpErrorMap) -> Self:
        self = super().__new__(cls)
        self._ops = ops
        self._errors = errors
        return self

    @staticmethod
    def resolve_identity(request: Request) -> ClientIdentity:
        """FastAPI dependency: the declared identity, or the anonymous fallback.

        A route that declares this dependency alone accepts an anonymous caller
        (a read); a write route pairs it with :meth:`resolve_scope`, so the write
        is refused before this ever returns a stand-in.
        """
        parsed = ClientHeaders.identity_from(request)
        return parsed if parsed is not None else ANONYMOUS_REST

    @staticmethod
    def read_scope(request: Request) -> Scope | None:
        """Resolve a reader without registering a new session."""
        identity = ClientHeaders.identity_from(request)
        if identity is None:
            return None
        return RestCaller._reader(request, identity)

    @staticmethod
    def named_reader(request: Request) -> Scope:
        """Keep the identity challenge on public frame reads without a lease."""
        return RestCaller._reader(request, RestCaller.resolve_writer(request))

    @staticmethod
    def _reader(request: Request, identity: ClientIdentity) -> Scope:
        return (
            Scope.reader(identity, ClientHost.of_connection(request))
            .from_terminal(TerminalOrigin.from_headers(request.headers))
            .from_socket(request.scope)
            .from_provider(request.headers.get("X-Lux-Files-Session", ""))
        )

    @staticmethod
    def resolve_scope(request: Request) -> Scope:
        """FastAPI dependency: the owning scope for a write route, from its identity.

        The mounted :class:`RestSurface` stores its :class:`RestCaller` on
        ``app.state``, so every write route shares one resolver as a single
        ``scope`` parameter rather than threading it through each route.
        """
        caller = cast("RestCaller", request.app.state.rest_caller)
        return caller.resolve(request)

    @staticmethod
    def resolve_writer(request: Request) -> ClientIdentity:
        """FastAPI dependency: the declared identity of a write that owns no UI.

        A write that leaves nothing in the Hub store -- a screenshot writes a
        file on the display host -- still needs a named, well-formed caller, but
        records no session: a capture-only app under the never-expiring app
        lease would otherwise outlive its process in the session list. The
        challenge and the malformed-identity rejection are the ones a scoped
        write gets.
        """
        caller = cast("RestCaller", request.app.state.rest_caller)
        return caller.declared(request)

    def resolve(self, request: Request) -> Scope:
        """Return the scope this request's writes own, or reject an unidentified one.

        A named request records its declared identity through
        :data:`session_identify_command` -- the same code path MCP's ``identify``
        runs -- so a future check added to the command fires for both surfaces.
        A request that carries no identity is refused with the
        ``identification_required`` challenge before the command ever runs.

        The headers are read through the one shared :class:`ClientHeaders`
        contract, so the header names live in a single place both the client and
        the Hub read; the connection id comes from :class:`ConnectionSeed`, shared
        with the WebSocket listen leg, so a caller that registers a callback over
        REST and listens over the WebSocket resolves to one connection on both.
        """
        declaration = self._declaration(request)
        scope = (
            Scope.observed(
                ConnectionSeed(declaration).connection_id,
                ClientHost.of_connection(request),
            )
            .from_terminal(TerminalOrigin.from_headers(request.headers))
            .from_socket(request.scope)
            .with_window_keys(request.headers.get("X-Lux-Window-Key", ""))
        )
        if values := request.headers.getlist(OwedEnd.HEADER):
            try:
                (value,) = values
                scope = scope.ending(OwedEnd.from_header(value))
            except ValueError as exc:
                raise HTTPException(422, "Invalid owner end condition") from exc
        ctx: CommandCtx[SessionOps] = CommandCtx(ops=self._ops, identity=ANONYMOUS_REST)
        outcome: Identified | OpError = asyncio.run(
            session_identify_command.execute(ctx, declaration, scope=scope)
        )
        self._errors.respond(outcome)
        return scope.from_click(request.headers.get("X-Lux-Launch", "")).from_provider(
            request.headers.get("X-Lux-Files-Session", "")
        )

    def declared(self, request: Request) -> ClientIdentity:
        """Return the request's validated identity without recording a session.

        The challenge for a missing declaration and the named rejection for a
        malformed one are the same ones :meth:`resolve` raises; only the
        ``identify`` that binds a session is skipped.
        """
        return self._errors.respond(
            IdentityOperations.validate(self._declaration(request))
        )

    def _declaration(self, request: Request) -> dict[str, object]:
        """Read the identity headers, or raise the identification challenge."""
        declaration = ClientHeaders.declaration_from(request)
        if declaration is None:
            raise HTTPException(
                status_code=self._errors.status_for("identification_required"),
                detail=_CHALLENGE_REASON,
                headers={ClientHeaders.CHALLENGE: _CHALLENGE_REASON},
            )
        return declaration


# The route-parameter forms of the three dependencies, declared once for every
# router: a read takes CallerIdentity; a write that owns UI takes OwningScope
# (with CallerIdentity for its Ctx); a write that owns no UI takes WritingIdentity.
CallerIdentity = Annotated[ClientIdentity, Depends(RestCaller.resolve_identity)]
OwningScope = Annotated[Scope, Depends(RestCaller.resolve_scope)]
ReadingScope = Annotated[Scope | None, Depends(RestCaller.read_scope)]
NamedReader = Annotated[Scope, Depends(RestCaller.named_reader)]
WritingIdentity = Annotated[ClientIdentity, Depends(RestCaller.resolve_writer)]
