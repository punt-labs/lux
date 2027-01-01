"""A request the Hub relayed to the terminal helper, checked field by field."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.client.request_server import RequestRefusedError
from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.launcher_changes import (
    LauncherAddRequest,
    LauncherRemoveRequest,
)
from punt_lux.wire.stream.launcher_requests import LauncherListRequest
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.session_requests import (
    FolderRequest,
    KillRequest,
    ListRequest,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.stream.control import ControlRequest

    type _Request = (
        ListRequest
        | KillRequest
        | FolderRequest
        | LauncherListRequest
        | LauncherAddRequest
        | LauncherRemoveRequest
    )

_REQUEST_ID = 2  # the daemon exchange is one hello (id 1) and one request
_ECHO_LIMIT = 64  # a caller's field or operation name, echoed in a refusal


class RelayedRequest:
    """One relayed ``(service, operation, payload)``, refused unless it is ours.

    It accepts the operations the helper serves and only the fields each takes,
    whatever the front door did: a ``new`` names a launcher and a retry token,
    never a command line. ``launcher_add`` carries one and starts nothing.
    """

    SERVICE: ClassVar[str] = "terminal"
    _FIELDS: ClassVar[dict[str, frozenset[str]]] = {
        "new": frozenset({"label", "launcher", "token", "cols", "rows"}),
        "ls": frozenset(),
        "kill": frozenset({"session"}),
        "folder": frozenset({"session"}),
        "launcher_ls": frozenset(),
        "launcher_add": frozenset({"name", "command", "cwd"}),
        "launcher_remove": frozenset({"name"}),
    }
    _REQUESTS: ClassVar[dict[str, type[_Request]]] = {
        "ls": ListRequest,
        "kill": KillRequest,
        "folder": FolderRequest,
        "launcher_ls": LauncherListRequest,
        "launcher_add": LauncherAddRequest,
        "launcher_remove": LauncherRemoveRequest,
    }

    _service: str
    _operation: str
    _payload: Mapping[str, object]

    def __new__(
        cls, service: str, operation: str, payload: Mapping[str, object]
    ) -> Self:
        self = super().__new__(cls)
        self._service, self._operation, self._payload = service, operation, payload
        return self

    def control_request(self) -> ControlRequest:
        """Return the daemon request this relayed request asks for.

        Raises:
            RequestRefusedError: The service or operation is not served
                (``not_found``), or a field is unknown, missing or malformed
                (``invalid_request``).
        """
        if self._service != self.SERVICE:
            raise RequestRefusedError(
                "not_found", f"this helper does not serve {self._echo(self._service)}"
            )
        if self._operation not in self._FIELDS:
            raise RequestRefusedError(
                "not_found",
                f"terminal does not serve the operation {self._echo(self._operation)}",
            )
        try:
            return self._checked()
        except ControlError as error:
            raise RequestRefusedError("invalid_request", str(error)) from error

    def _checked(self) -> ControlRequest:
        unknown = sorted(set(self._payload) - self._FIELDS[self._operation])
        if unknown:
            names = self._echo(", ".join(map(str, unknown)))
            raise ControlError(f"{self._operation}: unexpected fields {names}")
        if self._operation == "new":
            return self._new()
        request = self._REQUESTS[self._operation]
        fields = {"id": _REQUEST_ID, "op": request.OP, **self._payload}
        return request.from_dict(fields)

    def _new(self) -> NewRequest:
        if not self._payload.get("token"):
            # A relay that times out is retried, and only a token makes the retry
            # return the first terminal instead of starting a second shell.
            raise ControlError("new: a retry token is required")
        defaults: dict[str, object] = {
            "id": _REQUEST_ID,
            "op": "new",
            "label": "",
            "launcher": "",
            "cols": 80,
            "rows": 24,
        }
        return NewRequest.from_dict(defaults | dict(self._payload))

    @staticmethod
    def _echo(text: str) -> str:
        """Return ``text`` escaped to one printable line, cut to the echo limit."""
        return ascii(text)[:_ECHO_LIMIT]
