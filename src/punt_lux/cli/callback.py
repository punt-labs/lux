"""``lux callback register|unregister`` -- the session's menu callbacks.

``callback pending`` has no REST route by ratified design
(``tests/rest/test_app.py`` ``_MCP_ONLY``): a stateless REST request cannot
bind to the listen leg's ``take`` drain that delivers it, so no REST-backed
CLI verb can exist. Not shipped here; not a gap in this mission's scope.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

import typer

from punt_lux.cli._shared import (
    AgentFlag,
    AsFlag,
    JsonFlag,
    KindFlag,
    NameFlag,
    OutputFlags,
    QuietFlag,
    RepoFlag,
    VerboseFlag,
    connect_client,
    identity_from_flags,
    run,
    scope_for,
)
from punt_lux.commands import (
    CallbackRegisterOps,
    Ctx,
    callback_register,
)
from punt_lux.commands.callback_unregister import callback_unregister
from punt_lux.wire.operations.callback_fields import CallbackFields
from punt_lux.wire.operations.callbacks import (
    RegisterCallbackRequest,
    UnregisterCallbackRequest,
)

if TYPE_CHECKING:
    from punt_lux.client._callback_ops import CallbackConvenienceOps
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.operations import Ok, OpError, Scope

__all__ = ["callback_app"]


@final
class _CallbackAdapter:
    """Satisfies ``CallbackRegisterOps`` over the transport's convenience shape.

    ``register_callback(callback_id, label)`` and
    ``unregister_callback(callback_id)`` are the shapes production callers hold;
    the commands need the Protocol's ``(request, *, scope)`` one.
    """

    _client: CallbackConvenienceOps
    __slots__ = ("_client",)

    def __new__(cls, client: CallbackConvenienceOps) -> Self:
        self = super().__new__(cls)
        self._client = client
        return self

    def register_callback(
        self, request: RegisterCallbackRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        del scope  # REST composes scope from headers, not this parameter
        if not isinstance(request, RegisterCallbackRequest):
            return request
        return self._client.register_callback(*request.rest_args())

    def unregister_callback(
        self, request: UnregisterCallbackRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        del scope  # REST composes scope from headers, not this parameter
        if not isinstance(request, UnregisterCallbackRequest):
            return request
        return self._client.unregister_callback(request.callback_id)


class CallbackCommands:
    """The ``lux callback`` verbs, registered on :data:`callback_app`."""

    @staticmethod
    def _output(json_out: bool, verbose: bool, quiet: bool) -> OutputFlags:
        return OutputFlags(json_out=json_out, verbose=verbose, quiet=quiet)

    @staticmethod
    def _ctx(identity: ClientIdentity) -> Ctx[CallbackRegisterOps]:
        ops = _CallbackAdapter(connect_client(identity=identity))
        return Ctx(ops=ops, identity=identity)

    @staticmethod
    def register(
        callback_id: str = typer.Argument(help="Opaque callback id the caller owns."),
        label: str = typer.Argument(help="Menu label the callback appears under."),
        *,
        as_: AsFlag = None,
        kind: KindFlag = None,
        name: NameFlag = None,
        repo: RepoFlag = None,
        agent: AgentFlag = None,
        json_out: JsonFlag = False,
        verbose: VerboseFlag = False,
        quiet: QuietFlag = False,
    ) -> None:
        """Register a menu callback the caller's session will receive clicks on."""
        flags = CallbackCommands._output(json_out, verbose, quiet)
        identity = identity_from_flags(
            as_=as_, kind=kind, name=name, repo=repo, agent=agent
        )
        request = RegisterCallbackRequest.parse(CallbackFields(callback_id, label))
        ctx = CallbackCommands._ctx(identity)
        run(callback_register(ctx, request, scope=scope_for(identity)), flags)

    @staticmethod
    def unregister(
        callback_id: str = typer.Argument(help="Id the callback was registered under."),
        *,
        as_: AsFlag = None,
        kind: KindFlag = None,
        name: NameFlag = None,
        repo: RepoFlag = None,
        agent: AgentFlag = None,
        json_out: JsonFlag = False,
        verbose: VerboseFlag = False,
        quiet: QuietFlag = False,
    ) -> None:
        """Withdraw a menu callback the caller's session registered."""
        flags = CallbackCommands._output(json_out, verbose, quiet)
        identity = identity_from_flags(
            as_=as_, kind=kind, name=name, repo=repo, agent=agent
        )
        request = UnregisterCallbackRequest.parse(callback_id)
        ctx = CallbackCommands._ctx(identity)
        run(callback_unregister(ctx, request, scope=scope_for(identity)), flags)


callback_app = typer.Typer(
    name="callback",
    help="Register and withdraw the session's menu callbacks.",
    no_args_is_help=True,
)
callback_app.command("register")(CallbackCommands.register)
callback_app.command("unregister")(CallbackCommands.unregister)
