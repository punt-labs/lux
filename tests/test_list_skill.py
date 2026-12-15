"""The lux:list skill tells the agent how to pick a unique row key."""

from __future__ import annotations

from pathlib import Path

_SKILL = Path(__file__).resolve().parents[1] / "plugin" / "skills" / "list" / "SKILL.md"


def test_skill_requires_a_unique_non_empty_key_per_row() -> None:
    text = _SKILL.read_text(encoding="utf-8")
    assert "unique" in text
    assert "non-empty" in text


def test_skill_shows_key_column_for_a_repeating_first_column() -> None:
    text = _SKILL.read_text(encoding="utf-8")
    assert 'key_column="ID"' in text
