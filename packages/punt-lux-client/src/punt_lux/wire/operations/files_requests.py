"""The request to open a folder or file in the Files window."""

from __future__ import annotations

from typing import ClassVar, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from pydantic_core import PydanticCustomError

from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.service_requests import RelayRequest

__all__ = ["OpenFilesRequest"]


class OpenFilesRequest(BaseModel):
    """Show the folder or file at ``path``, on the Hub's own machine."""

    model_config = ConfigDict(frozen=True)

    SERVICE: ClassVar[str] = "files"
    OPERATION: ClassVar[str] = "open"

    path: str = Field(min_length=1, max_length=4096)

    @model_validator(mode="after")
    def _need_a_full_path(self) -> Self:
        # A relative path would be taken from a folder the caller never saw.
        if not self.path.startswith(("/", "~")):
            raise PydanticCustomError(
                "full_path", "path must be a full path or start with ~"
            )
        return self

    @classmethod
    def parse(cls, path: str) -> OpenFilesRequest | OpError:
        """Validate ``path``, or return an ``OpError`` instead of raising."""
        try:
            return cls(path=path)
        except ValidationError as exc:
            return OpError.from_validation(exc)

    def relayed(self) -> RelayRequest:
        """Return the request the Hub relays to the Files daemon."""
        payload: dict[str, object] = {"path": self.path}
        return RelayRequest(
            service=self.SERVICE, operation=self.OPERATION, payload=payload
        )
