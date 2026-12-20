"""CLI-adapter tests for the root ``lux doctor`` command."""

from __future__ import annotations

import sys
from unittest.mock import patch

from typer.testing import CliRunner

from punt_lux.cli.__main__ import app

runner = CliRunner()


def test_doctor_names_the_uv_install_when_the_display_extra_is_missing() -> None:
    # A None entry in sys.modules makes ``from imgui_bundle import imgui`` raise
    # ImportError, which is what a machine without the display extra sees.
    with patch.dict(sys.modules, {"imgui_bundle": None}):
        result = runner.invoke(app, ["doctor"])
    assert "imgui-bundle not installed" in result.output
    assert "uv tool install 'punt-lux[display]'" in result.output
    assert "pip install" not in result.output
