"""AgentSceneNaming rewrites a published payload's scene id into the agent's own."""

from __future__ import annotations

import logging

import pytest

from punt_lux.hub.agent_scene_naming import AgentSceneNaming
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId

_MINE = ConnectionId("c1")
_OTHER = ConnectionId("c2")


def test_a_store_key_of_this_connection_is_translated_to_its_local_id() -> None:
    key = ConnectionScopedId.compose(_MINE, "chart")
    out = AgentSceneNaming(_MINE).agent_facing({"scene_id": key, "n": 1})
    assert out == {"scene_id": "chart", "n": 1}


def test_translation_returns_a_copy_and_leaves_the_payload_alone() -> None:
    key = ConnectionScopedId.compose(_MINE, "chart")
    payload = {"scene_id": key}
    AgentSceneNaming(_MINE).agent_facing(payload)
    assert payload == {"scene_id": key}


@pytest.mark.parametrize(
    "payload",
    [{"other": 1}, {"scene_id": 7}, {"scene_id": None}, {"scene_id": "chart"}],
)
def test_a_payload_without_a_store_key_passes_through_unchanged(
    payload: dict[str, object],
) -> None:
    assert AgentSceneNaming(_MINE).agent_facing(payload) is payload


def test_a_malformed_key_passes_through_unchanged() -> None:
    payload = {"scene_id": ""}
    assert AgentSceneNaming(_MINE).agent_facing(payload) is payload


def test_another_connections_key_is_left_as_is_and_logged_without_the_key(
    caplog: pytest.LogCaptureFixture,
) -> None:
    key = ConnectionScopedId.compose(_OTHER, "secret-scene")
    payload = {"scene_id": key}
    with caplog.at_level(logging.INFO):
        out = AgentSceneNaming(_MINE).agent_facing(payload)
    assert out is payload
    assert "secret-scene" not in caplog.text


def test_another_connections_key_logs_one_info_record_naming_this_connection(
    caplog: pytest.LogCaptureFixture,
) -> None:
    key = ConnectionScopedId.compose(_OTHER, "chart")
    with caplog.at_level(logging.INFO):
        AgentSceneNaming(_MINE).agent_facing({"scene_id": key})
    records = [r for r in caplog.records if r.name == "punt_lux.hub.agent_scene_naming"]
    assert [r.levelno for r in records] == [logging.INFO]
    assert "c1" in records[0].getMessage()


def test_this_connections_key_logs_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    key = ConnectionScopedId.compose(_MINE, "chart")
    with caplog.at_level(logging.INFO):
        AgentSceneNaming(_MINE).agent_facing({"scene_id": key})
    assert caplog.records == []
