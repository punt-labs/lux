"""CLI-adapter tests for the root ``lux doctor`` command."""

from __future__ import annotations

import json
import sys
from unittest.mock import patch

from typer.testing import CliRunner

from punt_lux.cli.__main__ import app

runner = CliRunner()


def test_doctor_json_survives_quiet_and_missing_host() -> None:
    with patch("punt_lux.service.opencode_doctor.shutil.which", return_value=None):
        args = ["doctor", "--host", "opencode", "--json", "--quiet"]
        result = runner.invoke(app, args)
    assert result.exit_code == 1
    data = json.loads(result.stdout)
    assert data["failed"] >= 1
    assert any(
        check["status"] == "fail" and "OpenCode CLI missing" in check["message"]
        for check in data["checks"]
    )


def test_doctor_names_the_uv_install_when_the_display_extra_is_missing() -> None:
    # A None entry in sys.modules makes ``from imgui_bundle import imgui`` raise
    # ImportError, which is what a machine without the display extra sees.
    with patch.dict(sys.modules, {"imgui_bundle": None}):
        result = runner.invoke(app, ["doctor"])
    assert "imgui-bundle not installed" in result.output
    assert "uv tool install 'punt-lux[display]'" in result.output
    assert "pip install" not in result.output
