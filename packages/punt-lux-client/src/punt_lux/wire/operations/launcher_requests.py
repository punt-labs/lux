"""The launcher operations' request models, each relayed to a terminal daemon."""

from __future__ import annotations

from typing import ClassVar, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)
from pydantic_core import PydanticCustomError

from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.service_requests import RelayRequest

__all__ = ["AddLauncherRequest", "ListLaunchersRequest", "RemoveLauncherRequest"]


class ListLaunchersRequest(BaseModel):
    """List one machine's launchers; an omitted ``host`` is the Hub's own."""

    model_config = ConfigDict(frozen=True)

    OPERATION: ClassVar[str] = "launcher_ls"

    host: str | None = None  # absent means the Hub's own host

    @classmethod
    def parse(cls, host: str | None = None) -> ListLaunchersRequest | OpError:
        """Validate the request, or return an ``OpError`` instead of raising."""
        try:
            return cls(host=host)
        except ValidationError as exc:
            return OpError.from_validation(exc)

    def relayed(self) -> RelayRequest:
        """Return the request the Hub relays to the terminal helper."""
        return RelayRequest(
            service="terminal", operation=self.OPERATION, host=self.host
        )


class AddLauncherRequest(BaseModel):
    """Add a launcher until the terminal daemon stops."""

    model_config = ConfigDict(frozen=True)

    OPERATION: ClassVar[str] = "launcher_add"

    name: str = Field(min_length=1, max_length=64)
    command: str = Field(max_length=4096)
    cwd: str = Field(default="", max_length=4096)  # empty is the user's home
    host: str | None = None  # absent means the Hub's own host

    @model_validator(mode="after")
    def _need_a_full_cwd(self) -> Self:
        # A relative path would be taken from a directory the caller never saw.
        if self.cwd and not self.cwd.startswith(("/", "~")):
            raise PydanticCustomError(
                "full_cwd", "cwd must be a full path or start with ~"
            )
        return self

    @classmethod
    def parse(
        cls, name: str, command: str, cwd: str = "", host: str | None = None
    ) -> AddLauncherRequest | OpError:
        """Validate the request, or return an ``OpError`` instead of raising."""
        try:
            return cls(name=name, command=command, cwd=cwd, host=host)
        except ValidationError as exc:
            return OpError.from_validation(exc)

    def relayed(self) -> RelayRequest:
        """Return the request the Hub relays to the terminal helper."""
        payload: dict[str, object] = {
            "name": self.name,
            "command": self.command,
            "cwd": self.cwd,
        }
        return RelayRequest(
            service="terminal",
            operation=self.OPERATION,
            payload=payload,
            host=self.host,
        )


class RemoveLauncherRequest(BaseModel):
    """Remove a launcher that was added at runtime."""

    model_config = ConfigDict(frozen=True)

    OPERATION: ClassVar[str] = "launcher_remove"

    name: str = Field(min_length=1, max_length=64)
    host: str | None = None  # absent means the Hub's own host

    @classmethod
    def parse(
        cls, name: str, host: str | None = None
    ) -> RemoveLauncherRequest | OpError:
        """Validate the request, or return an ``OpError`` instead of raising."""
        try:
            return cls(name=name, host=host)
        except ValidationError as exc:
            return OpError.from_validation(exc)

    def relayed(self) -> RelayRequest:
        """Return the request the Hub relays to the terminal helper."""
        return RelayRequest(
            service="terminal",
            operation=self.OPERATION,
            payload={"name": self.name},
            host=self.host,
        )
