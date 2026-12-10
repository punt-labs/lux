"""The installer's verify step fails the install when ``lux doctor`` fails."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_START = "# --- Step 10: Verify ---"
_END = "# --- Done ---"


def _verify_step() -> str:
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    return script.split(_START, 1)[1].split(_END, 1)[0]


def _run_verify(
    tmp_path: Path, *, doctor_exit: int
) -> subprocess.CompletedProcess[str]:
    binary = tmp_path / "lux"
    binary.write_text(
        f'#!/bin/sh\n[ "$1" = doctor ] && exit {doctor_exit}\nexit 0\n',
        encoding="utf-8",
    )
    binary.chmod(0o755)
    harness = "\n".join(
        (
            f'BINARY="{binary}"',
            "info() { :; }",
            'fail() { printf "FAILED: %s\\n" "$1"; exit 1; }',
            _verify_step(),
            'printf "REACHED-READY\\n"',
        )
    )
    return subprocess.run(
        [shutil.which("bash") or "/bin/bash", "-c", harness],
        capture_output=True,
        text=True,
        check=False,
    )


def test_failed_doctor_fails_the_install(tmp_path: Path) -> None:
    result = _run_verify(tmp_path, doctor_exit=1)
    assert result.returncode == 1
    assert "FAILED: lux doctor reported a failed check" in result.stdout
    assert "REACHED-READY" not in result.stdout


def test_passing_doctor_lets_the_install_finish(tmp_path: Path) -> None:
    result = _run_verify(tmp_path, doctor_exit=0)
    assert result.returncode == 0
    assert "REACHED-READY" in result.stdout


def test_verify_step_still_calls_doctor() -> None:
    assert '"$BINARY" doctor' in _verify_step()


def test_version_failure_does_not_fail_the_install() -> None:
    assert '"$BINARY" version || true' in _verify_step()
