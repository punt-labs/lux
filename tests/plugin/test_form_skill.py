"""The form skill's recipe: a per-form Submit topic, a caller-scoped recovery."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_SKILL = Path(__file__).parents[2] / "plugin" / "skills" / "scene-form" / "SKILL.md"


@pytest.fixture(scope="module")
def skill() -> str:
    return _SKILL.read_text(encoding="utf-8")


def test_the_submit_topic_is_fresh_per_form_instance(skill: str) -> None:
    assert re.search(r'topic="form\.submit\.<[a-z-]+>"', skill)


def test_no_step_uses_the_bare_shared_submit_topic(skill: str) -> None:
    assert not re.search(r'"form\.submit"', skill)


def test_the_receive_check_compares_the_scene_and_the_element(skill: str) -> None:
    assert '"scene_id"' in skill
    assert '"element_id"' in skill
    assert "payload" in skill


def test_the_recipe_unsubscribes_on_completion_and_on_cancellation(
    skill: str,
) -> None:
    assert skill.count("topic_unsubscribe(") >= 2
    assert "mcp__lux__topic_unsubscribe" in skill


def test_the_skill_says_unsubscribing_does_not_clear_queued_events(
    skill: str,
) -> None:
    assert "does not clear events already queued" in skill


def test_recovery_reads_the_callers_own_scene_not_the_listing(skill: str) -> None:
    assert "local_id" not in skill
    assert "scene_ls" not in skill
    assert 'scene_inspect(scene_id="settings-form")' in skill
