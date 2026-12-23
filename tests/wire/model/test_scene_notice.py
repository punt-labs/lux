"""Sidebar changes never embed scene contents or use a null title for closure."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from punt_lux.wire.model.messages.listen import ServerFrames
from punt_lux.wire.model.messages.scene_notice import SceneNotice, SceneRemoved


def test_scene_notices_round_trip_distinct_kinds() -> None:
    for notice in (
        SceneNotice(scene_id="review", title=""),
        SceneRemoved(scene_id="review"),
    ):
        assert ServerFrames.validate_json(notice.model_dump_json()) == notice
    with pytest.raises(ValidationError):
        ServerFrames.validate_json('{"kind":"scene","scene_id":"review","title":null}')
