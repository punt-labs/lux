"""Only structured post contents cross the input boundary."""

import pytest
from pydantic import ValidationError

from punt_lux.wire.operations.board import BoardPost


@pytest.mark.parametrize(
    "key",
    ["author", "room_id", "layout_id", "entry_id", "sequence", "hub_id", "time_us"],
)
def test_no_forged_metadata(key: str) -> None:
    post = BoardPost(request_id="r", kind="note", payload={})
    with pytest.raises(ValidationError):
        BoardPost.model_validate({**post.model_dump(), key: "forged"})


@pytest.mark.parametrize("kind", ["correction", "proposed_fix"])
def test_missing_parent(kind: str) -> None:
    with pytest.raises(ValidationError):
        BoardPost.model_validate({"request_id": "r", "kind": kind, "payload": {}})
