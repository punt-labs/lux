"""The installer's verify step fails the install when ``lux doctor`` fails."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_VERIFY = "# --- Step 10: Verify ---"
_SETTINGS_END = 'MARKETPLACE_REPO="'


def _run_install_tail(
    tmp_path: Path, *, doctor_exit: int, running: str = ""
) -> subprocess.CompletedProcess[str]:
    """Run the shipped shell options, helpers and verify-to-done steps.

    The preamble (``set -eu``, colors, ``info``/``fail``) and the tail from the
    verify step to the end are the script's own text, run by ``sh`` as shipped.
    """
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    for marker in (_SETTINGS_END, _VERIFY):
        # Without both markers the split would run the whole real installer.
        assert marker in script, f"install.sh lost the marker {marker!r}"
    preamble = script.split(_SETTINGS_END, 1)[0]
    tail = script.split(_VERIFY, 1)[1]
    binary = tmp_path / "lux"
    binary.write_text(
        f'#!/bin/sh\n[ "$1" = doctor ] && exit {doctor_exit}\nexit 0\n',
        encoding="utf-8",
    )
    binary.chmod(0o755)
    # Stands in for the real pgrep, so no test sees this machine's daemons.
    pgrep = tmp_path / "pgrep"
    pgrep.write_text(f'#!/bin/sh\n[ "$2" = "{running}" ]\n', encoding="utf-8")
    pgrep.chmod(0o755)
    program = f'{preamble}\nPLUGIN_NAME="lux"\nBINARY="{binary}"\n{tail}'
    return subprocess.run(
        [shutil.which("sh") or "/bin/sh", "-c", program],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ.get('PATH', '')}"},
    )


def test_failed_doctor_fails_the_install(tmp_path: Path) -> None:
    result = _run_install_tail(tmp_path, doctor_exit=1)
    assert result.returncode == 1
    assert "lux doctor reported a failed check" in result.stdout
    assert "is ready!" not in result.stdout


def test_passing_doctor_lets_the_install_finish(tmp_path: Path) -> None:
    result = _run_install_tail(tmp_path, doctor_exit=0)
    assert result.returncode == 0
    assert "is ready!" in result.stdout


def test_version_failure_does_not_fail_the_install() -> None:
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert '"$BINARY" version || true' in script.split(_VERIFY, 1)[1]


def test_verify_step_still_calls_doctor() -> None:
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert '"$BINARY" doctor' in script.split(_VERIFY, 1)[1]


def test_a_running_terminal_daemon_is_named_with_its_restart_command(
    tmp_path: Path,
) -> None:
    result = _run_install_tail(tmp_path, doctor_exit=0, running="luxd-pty")
    assert result.returncode == 0
    last = result.stdout.rstrip().splitlines()[-1]
    assert "was not restarted" in last
    assert "Run `lux terminal restart` to update it." in last
    assert "This ends the programs in your open terminals." in last


def test_no_terminal_daemon_means_no_terminal_warning(tmp_path: Path) -> None:
    result = _run_install_tail(tmp_path, doctor_exit=0, running="luxd-hub")
    assert result.returncode == 0
    assert "terminal" not in result.stdout


def test_the_installer_never_restarts_the_terminal_daemon() -> None:
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert '"$BINARY" terminal' not in script
