"""ShowInquiry — asks the Hub what became of a show whose reply never came."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final
from urllib.parse import quote

from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_reply import RestReply
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.scene_results import SceneShown
from punt_lux.wire.operations.show_outcome_reply import ShowOutcomeReply

if TYPE_CHECKING:
    from punt_lux.client.rest_transport import HttpTransport, HubUnavailableError
    from punt_lux.wire.operations import RenderRequest

__all__ = ["ShowInquiry"]


@final
class ShowInquiry:
    """Settle a stalled show with the outcome the Hub recorded for its request id."""

    _transport: HttpTransport
    _headers: dict[str, str]
    __slots__ = ("_headers", "_transport")

    def __new__(cls, transport: HttpTransport, headers: dict[str, str]) -> Self:
        self = super().__new__(cls)
        self._transport = transport
        self._headers = headers
        return self

    def resolve(
        self, request: RenderRequest, stall: HubUnavailableError
    ) -> SceneShown | OpError:
        """Return what the show came to: it applied, or the Hub never applied it.

        A request that named no id cannot be asked about, so the stall stands. An
        inquiry that stalls too raises its own error: nothing is known.

        Raises:
            HubUnavailableError: ``stall``, when the request has no id to ask about.
        """
        asked = request.show_request()
        if asked is None:
            raise stall
        path = f"/display/shows/{quote(asked.nonce, safe='')}/{asked.number}/outcome"
        call = HttpCall.command(path, self._headers)
        reply = ShowOutcomeReply(RestReply(self._transport.request(call)).read_json())
        outcome = reply.read()
        if isinstance(outcome, OpError):
            return outcome
        if outcome.outcome == "applied":
            return SceneShown(
                scene_id=request.scene_id, frame_generation=outcome.frame_generation
            )
        return OpError(
            code="timeout",
            reason="luxd did not answer the show and applied none of it; show again",
            retryable=True,
        )
