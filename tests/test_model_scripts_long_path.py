"""The model-check scripts must work from a checkout at any path length.

``fuzz -t`` crashes (Trace/BPT trap) when given a long absolute path, so the
scripts run it from the model's directory with the file's basename.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
BASH = Path(shutil.which("bash") or "/bin/bash")
PROBCLI = Path(os.environ.get("PROBCLI", Path.home() / "Applications/ProB/probcli"))

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(
        sys.platform == "win32" or shutil.which("fuzz") is None or not PROBCLI.exists(),
        reason="needs fuzz and probcli",
    ),
]


@pytest.mark.parametrize(
    "script",
    ["verify_peripheral_registry_model.sh", "verify_frame_visibility_model.sh"],
)
def test_model_script_passes_with_a_long_output_directory(
    script: str, tmp_path: Path
) -> None:
    long_dir = tmp_path / ("d" * 120) / ("e" * 120)
    env = {**os.environ, "MODEL_OUTPUT_DIR": str(long_dir), "PROBCLI": str(PROBCLI)}
    result = subprocess.run(
        [str(BASH), str(ROOT / "scripts" / "models" / script)],
        env=env,
        capture_output=True,
        text=True,
        timeout=900,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
