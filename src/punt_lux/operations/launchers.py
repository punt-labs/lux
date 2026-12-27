"""LauncherOperations — relay a launcher request to a machine's terminal daemon."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from pydantic import ValidationError

from punt_lux.wire.operations.addressed_host import AddressedHost
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.launcher_results import LauncherAdded, LauncherList
from punt_lux.wire.operations.menu_results import Ok
from punt_lux.wire.stream.control_fields import ControlError

if TYPE_CHECKING:
    from punt_lux.operations.services import ServiceOperations
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.launcher_requests import (
        AddLauncherRequest,
        ListLaunchersRequest,
        RemoveLauncherRequest,
    )
    from punt_lux.wire.operations.service_requests import RelayRequest

__all__ = ["LauncherOperations"]


@final
class LauncherOperations:
    """The launcher requests, each answered by the daemon that owns the list."""

    _services: ServiceOperations
    __slots__ = ("_services",)

    def __new__(cls, services: ServiceOperations) -> Self:
        self = super().__new__(cls)
        self._services = services
        return self

    def add_launcher(
        self, request: AddLauncherRequest | OpError, *, scope: Scope
    ) -> LauncherAdded | OpError:
        """Add a launcher until the daemon stops."""
        if isinstance(request, OpError):
            return request
        reply = self._ask(request.relayed(), scope)
        if isinstance(reply, OpError):
            return reply
        try:
            return LauncherAdded.model_validate({**reply, "name": request.name})
        except ValidationError as exc:
            return OpError.from_reply(exc)

    def list_launchers(
        self, request: ListLaunchersRequest | OpError, *, scope: Scope
    ) -> LauncherList | OpError:
        """List the launchers and what is wrong with their file."""
        if isinstance(request, OpError):
            return request
        reply = self._ask(request.relayed(), scope)
        if isinstance(reply, OpError):
            return reply
        try:
            return LauncherList.from_reply(reply)
        except ControlError as exc:
            return OpError(code="fault", reason=str(exc))

    def remove_launcher(
        self, request: RemoveLauncherRequest | OpError, *, scope: Scope
    ) -> Ok | OpError:
        """Remove an added launcher."""
        if isinstance(request, OpError):
            return request
        reply = self._ask(request.relayed(), scope)
        return reply if isinstance(reply, OpError) else Ok()

    def _ask(self, request: RelayRequest, scope: Scope) -> dict[str, object] | OpError:
        reply = self._services.relay(request, scope=scope)
        if not isinstance(reply, OpError):
            return reply.payload
        host = AddressedHost(request.host)
        return host.refusal(self._advised(reply, host))

    @staticmethod
    def _advised(error: OpError, host: AddressedHost) -> OpError:
        """Return ``error`` saying what the user can do about it."""
        reason = error.reason
        if error.code == "provider_unavailable":
            reason += (
                ". Check the host name; if the terminal daemon is not running "
                "there, start it with `lux terminal install`"
            )
        elif "does not serve the operation" in reason:
            reason = (
                "the terminal daemon is older than this Lux; run "
                f"`lux terminal restart`{host.there}. Open terminals keep "
                "their programs, unless that daemon is too old to hand them "
                "over, which ends them"
            )
        elif reason.startswith("no added launcher is called"):
            reason += f"; see `{host.list_command}`"
        elif reason.endswith("the change may have been made"):
            reason += f", check with `{host.list_command}`"
        return error.model_copy(update={"reason": reason})
