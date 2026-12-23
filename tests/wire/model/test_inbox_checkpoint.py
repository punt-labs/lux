"""Wake opt-in boundaries on a paired WebSocket."""

import pytest
from pydantic import ValidationError

from punt_lux.wire.model.messages.inbox_checkpoint import InboxCheckpoint
from punt_lux.wire.model.messages.listen import ClientFrames, RenewFrame, ServerFrames


def test_checkpoint_request_and_response_preserve_legacy_renew() -> None:
    assert RenewFrame().model_dump() == {"kind": "renew"}
    request = RenewFrame(checkpoint=5)
    answer = InboxCheckpoint(id=5, revision=0)
    assert ClientFrames.validate_json(request.model_dump_json()) == request
    assert ServerFrames.validate_json(answer.model_dump_json()) == answer
    with pytest.raises(ValidationError):
        ClientFrames.validate_python({"kind": "renew", "checkpoint": -1})
