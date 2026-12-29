"""The plugin's command names follow noun-verb, and ``/lux`` takes no y or n."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
COMMANDS = ROOT / "plugin" / "commands"
GUIDE = ROOT / "src" / "punt_lux" / "service" / "lux-guide.md"


def test_frame_ls_is_the_frame_listing_command() -> None:
    assert (COMMANDS / "frame-ls.md").is_file()
    assert not (COMMANDS / "list-frames.md").exists()


def test_frame_ls_command_calls_the_frame_ls_tool() -> None:
    text = (COMMANDS / "frame-ls.md").read_text(encoding="utf-8")
    assert "/lux:frame-ls" in text
    assert "mcp__plugin_lux_lux__frame_ls" in text
    assert "list_frames" not in text


def test_lux_command_offers_enable_disable_and_status_only() -> None:
    text = (COMMANDS / "lux.md").read_text(encoding="utf-8")
    assert 'argument-hint: "enable [project|local] | disable [project|local]"' in text
    assert "/lux y" not in text
    assert "/lux n" not in text


def test_lux_command_gives_an_unrecognized_argument_its_own_branch() -> None:
    text = (COMMANDS / "lux.md").read_text(encoding="utf-8")
    assert "### Unrecognized argument" in text
    assert "### No argument" in text
    unrecognized = text.split("### Unrecognized argument", 1)[1]
    assert "lux display mode on|off --repo" in unrecognized
    assert "is not a /lux argument" in unrecognized


def test_lux_command_description_names_what_it_does() -> None:
    text = (COMMANDS / "lux.md").read_text(encoding="utf-8")
    assert 'description: "Turn Lux integration on or off, or show its status"' in text


def test_deposited_guide_names_the_cli_for_the_display_preference() -> None:
    text = GUIDE.read_text(encoding="utf-8")
    assert "lux display mode" in text
    assert "scene_clear_all" in text


def test_frame_ls_slash_command_is_listed_in_the_reference() -> None:
    text = (ROOT / "docs" / "reference.md").read_text(encoding="utf-8")
    assert "/lux:frame-ls" in text


def test_scene_table_skill_description_covers_its_pass_through() -> None:
    text = (ROOT / "plugin" / "skills" / "scene-table" / "SKILL.md").read_text(
        encoding="utf-8"
    )
    description = text.split("allowed-tools:", 1)[0]
    assert "instead" not in description
    assert "scene_table" in description


def test_deposited_guide_does_not_offer_lux_y_or_n() -> None:
    text = GUIDE.read_text(encoding="utf-8")
    assert "/lux y" not in text
    assert "/lux n" not in text


_NOUNS = (
    "scene",
    "frame",
    "menu",
    "session",
    "topic",
    "callback",
    "display",
    "event",
    "error",
    "hub",
    "files",
)
_EXEMPT_SKILLS = frozenset({"elements"})
SKILLS = sorted(p.name for p in (ROOT / "plugin" / "skills").iterdir() if p.is_dir())


@pytest.mark.parametrize("skill", SKILLS)
def test_a_skill_directory_starts_with_a_surface_noun(skill: str) -> None:
    if skill in _EXEMPT_SKILLS:
        return
    assert skill.split("-")[0] in _NOUNS, skill


@pytest.mark.parametrize("skill", SKILLS)
def test_a_skill_names_itself_by_its_directory(skill: str) -> None:
    text = (ROOT / "plugin" / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    assert f"\nname: {skill}\n" in text


def test_no_command_shares_a_name_with_a_skill() -> None:
    commands = {p.stem for p in COMMANDS.glob("*.md")}
    assert commands.isdisjoint(SKILLS)
