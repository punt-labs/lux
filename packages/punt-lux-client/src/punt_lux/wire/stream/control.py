"""JSON control requests carried by channel-zero DATA frames."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import ClassVar, Protocol, Self, runtime_checkable

from punt_lux.wire.stream.attach import AttachRequest as AttachRequest
from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.control_json import ControlJson
from punt_lux.wire.stream.hello import HelloRequest as HelloRequest
from punt_lux.wire.stream.launcher_changes import (
    LauncherAddRequest as LauncherAddRequest,
    LauncherRemoveRequest as LauncherRemoveRequest,
)
from punt_lux.wire.stream.launcher_requests import (
    LauncherListRequest as LauncherListRequest,
)
from punt_lux.wire.stream.new_request import NewRequest as NewRequest
from punt_lux.wire.stream.rename_request import RenameRequest as RenameRequest
from punt_lux.wire.stream.session_requests import (
    FolderRequest as FolderRequest,
    KillRequest as KillRequest,
    ListRequest as ListRequest,
    WatchRequest as WatchRequest,
)
from punt_lux.wire.stream.theme_request import ThemeRequest as ThemeRequest

# Attach resumes only, sessions start with ``new``, a failure reply names its
# ``code``, watchers are told when the launcher list changes, launchers can be
# added and removed, a Display says which theme it wears, and a person's typed
# name can be given to a live session.
WIRE_VERSION = 10

type Request = (
    HelloRequest
    | AttachRequest
    | ListRequest
    | KillRequest
    | NewRequest
    | WatchRequest
    | LauncherListRequest
    | LauncherAddRequest
    | LauncherRemoveRequest
    | ThemeRequest
    | RenameRequest
    | FolderRequest
)


@runtime_checkable
class ControlRequest(Protocol):
    """Structural contract; requests own their validation and serialization."""

    @property
    def request_id(self) -> int: ...

    def to_dict(self) -> dict[str, object]: ...

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Self: ...


class ControlCodec:
    """Requests on channel zero, discriminated by ``op`` from a closed registry.

    The daemon's events share the frame but carry ``event`` instead of ``op``,
    so this decoder refuses them.
    """

    _DECODERS: ClassVar[dict[str, Callable[[Mapping[str, object]], Request]]] = {
        "hello": HelloRequest.from_dict,
        "attach": AttachRequest.from_dict,
        "list": ListRequest.from_dict,
        "kill": KillRequest.from_dict,
        "new": NewRequest.from_dict,
        "watch": WatchRequest.from_dict,
        "launcher_ls": LauncherListRequest.from_dict,
        "launcher_add": LauncherAddRequest.from_dict,
        "launcher_remove": LauncherRemoveRequest.from_dict,
        "theme": ThemeRequest.from_dict,
        "rename": RenameRequest.from_dict,
        "folder": FolderRequest.from_dict,
    }

    @classmethod
    def encode(cls, request: ControlRequest) -> bytes:
        return ControlJson.dump(request.to_dict())

    @classmethod
    def decode(cls, data: bytes) -> Request:
        fields = ControlJson.parse(data)
        operation = fields.get("op")
        if not isinstance(operation, str) or operation not in cls._DECODERS:
            raise ControlError("unknown control operation")
        return cls._DECODERS[operation](fields)
