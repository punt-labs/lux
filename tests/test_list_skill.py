"""The lux:scene-list skill tells the agent how to pick a unique row key."""

from __future__ import annotations

from pathlib import Path

from punt_lux.wire.model.compositions import TableComposition
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.submission_gate import SubmissionGate
from punt_lux.wire.operations.table import RenderTableRequest as TableRequest

_SKILL = (
    Path(__file__).resolve().parents[1]
    / "plugin"
    / "skills"
    / "scene-list"
    / "SKILL.md"
)


def test_skill_requires_a_unique_non_empty_key_per_row() -> None:
    text = _SKILL.read_text(encoding="utf-8")
    assert "unique" in text
    assert "non-empty" in text


def test_skill_shows_key_column_for_a_repeating_first_column() -> None:
    text = _SKILL.read_text(encoding="utf-8")
    assert 'key_column="ID"' in text


def test_skill_does_not_claim_duplicate_keys_share_a_selection() -> None:
    text = _SKILL.read_text(encoding="utf-8")
    assert "share a selection" not in text


def test_skill_names_the_rejection_a_duplicate_or_empty_key_gets() -> None:
    text = _SKILL.read_text(encoding="utf-8")
    assert "duplicate key value" in text
    assert "has an empty key value" in text


def _rejection(rows: list[list[object]]) -> str:
    request = TableRequest(
        scene_id="list",
        columns=["Name", "Team"],
        rows=rows,
        filters=[{"type": "search", "column": [0, 1]}],
    )
    roots = TableComposition.build(request.to_spec())
    return str(SubmissionGate().first_rejection(SceneId("list"), roots))


def test_list_with_a_duplicate_key_is_rejected() -> None:
    message = _rejection([["Sam", "Hub"], ["Sam", "Display"]])
    assert "duplicate key value 'Sam'" in message


def test_list_with_an_empty_key_is_rejected() -> None:
    message = _rejection([["Sam", "Hub"], ["", "Display"]])
    assert "row 1 has an empty key value" in message
