"""``callback unregister`` answers the same whether the entry was there or not."""

from __future__ import annotations

from punt_lux.wire.operations import OpError
from punt_lux.wire.operations.callbacks import UnregisterCallbackRequest


def test_an_empty_id_is_refused() -> None:
    assert isinstance(UnregisterCallbackRequest.parse(""), OpError)


def test_an_id_holding_a_slash_is_kept_whole() -> None:
    request = UnregisterCallbackRequest.parse("launcher:team/logs")
    assert isinstance(request, UnregisterCallbackRequest)
    assert request.callback_id == "launcher:team/logs"
