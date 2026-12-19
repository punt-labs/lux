"""The plugin's command names follow noun-verb, and ``/lux`` takes no y or n."""

from __future__ import annotations

from pathlib import Path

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
    assert "lux display mode" not in text


def test_deposited_guide_does_not_offer_lux_y_or_n() -> None:
    text = GUIDE.read_text(encoding="utf-8")
    assert "/lux y" not in text
    assert "/lux n" not in text
