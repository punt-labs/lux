"""The installer's verify step fails the install when ``lux doctor`` fails."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_VERIFY = "# --- Step 10: Verify ---"
_SERVICES = "# --- Step 5: Register luxd service ---"
_HEALTH = "# --- Step 6: Health-check luxd ---"
_DISPLAY_WARNING = (
    "The Display was not restarted. Run `lux display restart` to update it."
)
_SETTINGS_END = 'MARKETPLACE_REPO="'


def _run_install_tail(
    tmp_path: Path, *, doctor_exit: int, running: str = "", options: str = ""
) -> subprocess.CompletedProcess[str]:
    """Run the shipped shell options, helpers and verify-to-done steps.

    The preamble (``set -eu``, colors, ``info``/``fail``) and the tail from the
    verify step to the end are the script's own text, run by ``sh`` as shipped.
    ``options`` sets ``selection`` and ``local_display`` as the script's argument
    parser does, and then the service steps run too, before the verify step.
    """
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    for marker in (_SETTINGS_END, _SERVICES, _HEALTH, _VERIFY):
        # Without both markers the split would run the whole real installer.
        assert marker in script, f"install.sh lost the marker {marker!r}"
    preamble = script.split(_SETTINGS_END, 1)[0]
    tail = script.split(_VERIFY, 1)[1]
    if options:
        services = script.split(_SERVICES, 1)[1].split(_HEALTH, 1)[0]
        tail = f"{options}\n{services}\n{tail}"
    binary = tmp_path / "lux"
    binary.write_text(
        f'#!/bin/sh\necho "ran: $*"\n[ "$1" = doctor ] && exit {doctor_exit}\nexit 0\n',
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


def _run_with_slow_host(
    tmp_path: Path, *, failures: int, line: str
) -> tuple[subprocess.CompletedProcess[str], int]:
    """Verify against a doctor that prints *line* and fails its first *failures* runs."""
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    runs = tmp_path / "runs"
    binary = tmp_path / "lux"
    binary.write_text(
        f'#!/bin/sh\n[ "$1" = doctor ] || exit 0\necho run >> "{runs}"\n'
        f'[ "$(wc -l < "{runs}")" -gt {failures} ] && exit 0\necho "{line}"\nexit 1\n',
        encoding="utf-8",
    )
    pause = tmp_path / "sleep"
    pause.write_text("#!/bin/sh\n", encoding="utf-8")
    for tool in (binary, pause):
        tool.chmod(0o755)
    text = (
        script.split(_SETTINGS_END, 1)[0]
        + f'\nBINARY="{binary}"\nPLUGIN_NAME=lux\nset --\n'
        + script.split(_VERIFY, 1)[1]
    )
    result = subprocess.run(
        ["/bin/sh", "-c", text],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"},
    )
    return result, len(runs.read_text(encoding="utf-8").splitlines())


def test_the_install_waits_for_opencode_to_finish_loading(tmp_path: Path) -> None:
    result, runs = _run_with_slow_host(
        tmp_path, failures=2, line="✗ OpenCode registration: run install.sh"
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert runs == 3
    assert "✗" not in result.stdout


def test_an_opencode_that_never_loads_still_fails_the_install(tmp_path: Path) -> None:
    result, runs = _run_with_slow_host(
        tmp_path, failures=99, line="✗ OpenCode registration: run install.sh"
    )
    assert result.returncode != 0
    assert runs == 5
    assert result.stdout.count("✗ OpenCode registration") == 1


def test_any_other_failed_check_is_not_retried(tmp_path: Path) -> None:
    result, runs = _run_with_slow_host(tmp_path, failures=99, line="✗ Font: none")
    assert result.returncode != 0
    assert runs == 1
    assert "✗ Font: none" in result.stdout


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


@pytest.mark.parametrize(
    "options",
    ["selection=none; local_display=1", "selection=claude; local_display=0"],
    ids=["no-plugin", "no-display"],
)
def test_a_display_left_running_is_named_with_its_restart_command(
    tmp_path: Path, options: str
) -> None:
    result = _run_install_tail(
        tmp_path, doctor_exit=0, running="luxd-display", options=options
    )
    assert result.returncode == 0, result.stderr
    assert "ran: display" not in result.stdout
    assert _DISPLAY_WARNING in result.stdout.split("is ready!", 1)[1]


def test_a_display_the_installer_restarted_gets_no_warning(tmp_path: Path) -> None:
    result = _run_install_tail(
        tmp_path,
        doctor_exit=0,
        running="luxd-display",
        options="selection=claude; local_display=1",
    )
    assert result.returncode == 0, result.stderr
    assert "ran: display restart" in result.stdout
    assert _DISPLAY_WARNING not in result.stdout


@pytest.mark.parametrize("selection", ["none", "claude"])
def test_no_running_display_means_no_display_warning(
    tmp_path: Path, selection: str
) -> None:
    result = _run_install_tail(
        tmp_path, doctor_exit=0, options=f"selection={selection}; local_display=1"
    )
    assert result.returncode == 0, result.stderr
    assert "ran: display restart" not in result.stdout
    assert _DISPLAY_WARNING not in result.stdout
