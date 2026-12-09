"""FrameEndResult -- the typed result every frame-end door returns."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from punt_lux.wire.operations.frame_end import FrameEndResult


@pytest.mark.parametrize("outcome", ["removed", "owner_asked"])
def test_the_result_round_trips_through_its_json_form(outcome: str) -> None:
    result = FrameEndResult.model_validate({"frame_id": "f1", "outcome": outcome})

    assert FrameEndResult.model_validate(result.to_dict()) == result
    assert result.to_dict() == {"kind": "ok", "frame_id": "f1", "outcome": outcome}


def test_an_unknown_outcome_is_refused() -> None:
    with pytest.raises(ValidationError):
        FrameEndResult.model_validate({"frame_id": "f1", "outcome": "ended"})


def test_the_result_is_frozen() -> None:
    result = FrameEndResult(frame_id="f1", outcome="removed")

    with pytest.raises(ValidationError):
        result.frame_id = "f2"
