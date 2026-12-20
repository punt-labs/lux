"""The bundled beads applet is gone: no script, verb, hook spawn, or module."""

from __future__ import annotations

import importlib
import tomllib
from pathlib import Path

import pytest
from typer.testing import CliRunner

from punt_lux.cli.__main__ import app

_ROOT = Path(__file__).resolve().parents[1]


class TestBeadsRemoved:
    def test_pyproject_has_no_lux_beads_script(self) -> None:
        pyproject = tomllib.loads((_ROOT / "pyproject.toml").read_text())
        assert "lux-beads" not in pyproject["project"]["scripts"]

    def test_lux_help_lists_no_beads_verb(self) -> None:
        result = CliRunner().invoke(app, ["--help"])
        assert "beads" not in result.output.lower()

    def test_beads_verb_is_unknown(self) -> None:
        result = CliRunner().invoke(app, ["beads"])
        assert result.exit_code != 0

    def test_session_start_hook_does_not_spawn_lux_beads(self) -> None:
        hook = (_ROOT / "plugin" / "hooks" / "session-start.sh").read_text()
        assert "lux-beads" not in hook

    def test_repo_enabled_hook_does_not_name_lux_beads(self) -> None:
        hook = (_ROOT / "plugin" / "hooks" / "repo-enabled.sh").read_text()
        assert "lux-beads" not in hook

    def test_beads_package_is_not_importable(self) -> None:
        with pytest.raises(ModuleNotFoundError):
            importlib.import_module("punt_lux.beads")
