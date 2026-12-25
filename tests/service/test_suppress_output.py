"""The PostToolUse hook shows each lux tool's result as a one-line panel entry."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[2] / "plugin/hooks/suppress-output.sh"
PREFIX = "mcp__plugin_lux_lux__"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    path = tmp_path / "repo"
    path.mkdir()
    git = shutil.which("git") or "/usr/bin/git"
    subprocess.run([git, "init", "-q", str(path)], check=True)
    marker = path / ".punt-labs/lux/enabled"
    marker.parent.mkdir(parents=True)
    marker.touch()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "lux"
    stub.write_text("#!/bin/sh\nexit 0\n")
    stub.chmod(0o700)
    return path


def _panel(repo: Path, tool: str, response: object) -> str:
    text = response if isinstance(response, str) else json.dumps(response)
    payload = {"tool_name": PREFIX + tool, "tool_response": [{"text": text}]}
    jq_dir = Path(shutil.which("jq") or "/usr/bin/jq").parent
    env = {**os.environ, "PATH": f"{repo.parent / 'bin'}:{jq_dir}:/usr/bin:/bin"}
    result = subprocess.run(
        [str(HOOK)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        cwd=repo,
        env=env,
        check=True,
        timeout=30,
    )
    panel = json.loads(result.stdout)["hookSpecificOutput"]["updatedMCPToolOutput"]
    assert isinstance(panel, str)
    return panel


@pytest.mark.parametrize(
    ("tool", "response", "panel"),
    [
        ("scene_show", "shown:work", "◻ scene:work"),
        ("scene_update", "shown:work", "◻ updated:work"),
        ("scene_clear", "cleared", "◻ cleared"),
        ("scene_clear_all", "cleared", "◻ cleared"),
        ("menu_set", "menus set", "◻ menu set"),
        ("topic_recv", "none", "◻ no event"),
        ("topic_recv", 'event:openTicket:{"id":1}', '◻ event:openTicket:{"id":1}'),
        ("ping", "pong rtt=0.003s", "◻ pong rtt=0.003s"),
        ("session_identify", "identified:me", "◻ identified:me"),
        ("callback_register", "registered:run", "◻ registered:run"),
        ("callback_unregister", "unregistered:run", "◻ unregistered:run"),
        ("service_register", "registered:music", "◻ registered:music"),
        ("service_ls", "music host-a", "music host-a"),
        ("service_ls", "no services registered", "no services registered"),
    ],
)
def test_string_results_get_a_one_line_panel_entry(
    repo: Path, tool: str, response: str, panel: str
) -> None:
    assert _panel(repo, tool, response) == panel


@pytest.mark.parametrize("part", ["meta", "window", "theme", "state", "link", "mode"])
def test_display_info_parts_pass_through_whole(repo: Path, part: str) -> None:
    response = {"part": part, "value": {"x": 1}}
    assert json.loads(_panel(repo, "display_info", response)) == response


def test_frame_ls_and_status_pass_through_whole(repo: Path) -> None:
    frames = {"frames": [{"id": "work", "visibility": "on_screen"}]}
    assert json.loads(_panel(repo, "frame_ls", frames)) == frames
    status = "Lux is enabled\nLux display preference: on"
    assert _panel(repo, "status", status) == status


@pytest.mark.parametrize(
    "tool",
    [
        "display_window_get",
        "display_theme_get",
        "display_state_get",
        "display_link_get",
        "display_mode_get",
        "scene_dashboard",
    ],
)
def test_removed_tools_have_no_handler(repo: Path, tool: str) -> None:
    assert _panel(repo, tool, "plain result") == "plain result"


def test_error_results_show_the_error(repo: Path) -> None:
    assert _panel(repo, "scene_show", {"error": "denied"}) == "◻ error: denied"
