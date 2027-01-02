"""What a caller of ``open`` is told when Files does not answer."""

from __future__ import annotations

from typing import cast

from punt_lux.operations.files import FilesOperations
from punt_lux.operations.services import ServiceOperations
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.files_requests import OpenFilesRequest


class _SlowProvider:
    """A provider whose call runs out of time."""

    def relay(self, request: object, *, scope: Scope) -> OpError:
        del request, scope
        return OpError(code="timeout", reason="files on this host did not answer")


def test_a_timeout_says_the_page_may_still_open() -> None:
    operations = FilesOperations(cast("ServiceOperations", _SlowProvider()))
    request = OpenFilesRequest.parse("/tmp")

    told = operations.open_files(request, scope=cast("Scope", None))

    assert isinstance(told, OpError)
    assert (told.code, told.reason) == (
        "timeout",
        "Files is slow to answer; the page may still open; look before asking again",
    )
