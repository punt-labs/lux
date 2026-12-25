"""The daemon's answer to each request about launchers."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.wire.stream.launcher_changes import (
    LauncherAddRequest,
    LauncherRemoveRequest,
)
from punt_lux.wire.stream.launcher_requests import LauncherListRequest

if TYPE_CHECKING:
    from punt_lux.pty.launcher_catalogue import LauncherCatalogue

type LauncherRequest = LauncherListRequest | LauncherAddRequest | LauncherRemoveRequest


class LauncherControl:
    """List, add and remove on behalf of a control connection."""

    _catalogue: LauncherCatalogue

    def __new__(cls, catalogue: LauncherCatalogue) -> Self:
        self = super().__new__(cls)
        self._catalogue = catalogue
        return self

    def answer(self, request: LauncherRequest) -> dict[str, object]:
        """Return the reply's result.

        Raises:
            SessionRefusalError: The catalogue does not allow the change.
            ControlError: The entry to add is not a usable launcher.
        """
        if isinstance(request, LauncherAddRequest):
            added = self._catalogue.add(request.name, request.command, request.cwd)
            return {"table": added.to_toml()}
        if isinstance(request, LauncherRemoveRequest):
            self._catalogue.remove(request.name)
            return {}
        return self._catalogue.report().to_result()
