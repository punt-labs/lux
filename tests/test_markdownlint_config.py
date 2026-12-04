"""The markdownlint config skips the per-checkout CLAUDE.local.md."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_NPX = shutil.which("npx")
_CONFIGS = (".markdownlint-cli2.jsonc", ".markdownlint.jsonc")


@pytest.mark.skipif(_NPX is None, reason="npx is needed to run lint")
def test_a_claude_local_md_that_starts_with_an_import_line_passes_lint(
    tmp_path: Path,
) -> None:
    assert _NPX is not None
    for name in _CONFIGS:
        shutil.copy(_ROOT / name, tmp_path / name)
    (tmp_path / "CLAUDE.local.md").write_text("@.punt-labs/local/lux/CLAUDE.md\n")

    result = subprocess.run(
        [_NPX, "markdownlint-cli2", "**/*.md", "#node_modules"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
