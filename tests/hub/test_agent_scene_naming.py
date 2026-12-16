"""AgentSceneNaming: a published payload names its scene as the agent chose it."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.hub.agent_scene_naming import AgentSceneNaming
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId

if TYPE_CHECKING:
    import pytest

_MINE = ConnectionId("mine")
_OTHER = ConnectionId("other")


def test_the_callers_own_store_key_is_rewritten_to_its_local_id() -> None:
    key = ConnectionScopedId.compose(_MINE, "board")

    result = AgentSceneNaming(_MINE).agent_facing({"scene_id": key, "n": 1})

    assert result == {"scene_id": "board", "n": 1}


def test_rewriting_returns_a_copy_and_leaves_the_payload_alone() -> None:
    key = ConnectionScopedId.compose(_MINE, "board")
    payload = {"scene_id": key}

    AgentSceneNaming(_MINE).agent_facing(payload)

    assert payload == {"scene_id": key}


def test_a_key_of_another_connection_passes_through() -> None:
    key = ConnectionScopedId.compose(_OTHER, "board")
    payload = {"scene_id": key}

    assert AgentSceneNaming(_MINE).agent_facing(payload) == payload


def test_a_key_of_another_connection_is_logged_at_info_without_its_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    key = ConnectionScopedId.compose(_OTHER, "board")

    with caplog.at_level(logging.INFO, logger="punt_lux.hub.agent_scene_naming"):
        AgentSceneNaming(_MINE).agent_facing({"scene_id": key})

    (record,) = caplog.records
    assert record.levelno == logging.INFO
    assert "board" not in record.getMessage()


def test_a_scene_id_that_is_not_a_store_key_passes_through_unchanged() -> None:
    payload = {"scene_id": "board"}

    assert AgentSceneNaming(_MINE).agent_facing(payload) == payload


def test_a_payload_with_no_scene_id_passes_through_unchanged() -> None:
    payload = {"n": 1}

    assert AgentSceneNaming(_MINE).agent_facing(payload) == payload


def test_a_scene_id_that_is_not_a_string_passes_through_unchanged() -> None:
    payload: dict[str, object] = {"scene_id": 7}

    assert AgentSceneNaming(_MINE).agent_facing(payload) == payload
