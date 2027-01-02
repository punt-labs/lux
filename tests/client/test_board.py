"""Exercise the Python client's exact board HTTP contract."""

import asyncio

from punt_lux.client._rest_transport import _RestTransport
from punt_lux.client.board import BoardAccessor
from punt_lux.client.rest_http_call import HttpCall
from punt_lux.client.rest_transport import HttpResponse
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.operations.board import BoardPost, LocalBoard
from punt_lux.wire.operations.common import OpError


class RefusingHub:
    def __init__(self) -> None:
        self.calls: list[HttpCall] = []

    def request(self, call: HttpCall) -> HttpResponse:
        self.calls.append(call)
        if call.method == "GET":
            body = LocalBoard(room_id="local", rows=()).model_dump_json().encode()
            return HttpResponse(status=200, body=body)
        return HttpResponse(status=409, body=b'{"code":"rejected","reason":"conflict"}')


def test_one_call_per_request() -> None:
    hub = RefusingHub()
    rest = _RestTransport(hub, ClientIdentity(kind="cli", name="reader"))
    board = BoardAccessor(rest)
    assert asyncio.run(board.read()) == LocalBoard(room_id="local", rows=())
    post = BoardPost(request_id="one", kind="note", payload={})
    assert isinstance(asyncio.run(board.append(post)), OpError)
    assert hub.calls == [
        HttpCall.read("/board", rest.headers),
        HttpCall.post("/board", post, rest.headers),
    ]
