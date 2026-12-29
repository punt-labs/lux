"""The ops surface the ``files open`` command reads."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from punt_lux.wire.model.scope import Scope
    from punt_lux.wire.operations.common import OpError
    from punt_lux.wire.operations.files_requests import OpenFilesRequest
    from punt_lux.wire.operations.files_results import FilesOpened

__all__ = ["FilesOps"]


@runtime_checkable
class FilesOps(Protocol):
    """Open a folder or file in the Files window."""

    def open_files(
        self, request: OpenFilesRequest | OpError, *, scope: Scope
    ) -> FilesOpened | OpError:
        """Show what ``request`` names."""
        ...
