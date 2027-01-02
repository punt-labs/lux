"""The installer's verify step fails the install when ``lux doctor`` fails."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Literal

import pytest

pytest.importorskip("pyghostty")

from tests.files.child_environment import child_environment
from tests.files.supervisor_rig import SupervisorRig
from tests.installer_trust_assets import InstallerTrustAssets
from tests.live_luxd import until
from tests.pty.handover_rig import HandoverRig, handover_rig

ROOT = Path(__file__).resolve().parent.parent
_VERIFY = "# --- Step 10: Verify ---"
_TRUST = "# --- Install lux-trust ---"
_SERVICES = "# --- Step 5: Register luxd service ---"
_HEALTH = "# --- Step 6: Health-check luxd ---"
_DISPLAY_WARNING = (
    "The Display was not restarted. Run `lux display restart` to update it."
)
_SETTINGS_END = 'MARKETPLACE_REPO="'
_OPTIONS = "# --- Step 1: Prerequisites ---"
_PREREQUISITES = 'info "Checking prerequisites..."'
_TERMINAL = "# --- Step 5c: Update a running terminal daemon ---"
_LOOPBACK_PLAN = "Provision loopback mTLS via lux-trust local."


def _run_install_tail(
    tmp_path: Path,
    *,
    doctor_exit: int,
    running: str = "",
    options: str = "",
    state: str = "",
    daemon: HandoverRig | None = None,  # None: no real daemon to talk to.
    failed_restarts: int = 0,
    system: Literal["Darwin", "Linux"] = "Linux",
) -> subprocess.CompletedProcess[str]:
    """Run the shipped shell options, helpers and verify-to-done steps.

    The preamble (``set -eu``, colors, ``info``/``fail``) and the tail from the
    verify step to the end are the script's own text, run by ``sh`` as shipped.
    ``options`` sets ``selection`` and ``local_display`` as the script's argument
    parser does, and then the service steps run too, before the verify step.
    ``daemon`` answers ``lux terminal`` and the installed interpreter's question
    about it; without one the interpreter answers ``state``, or fails.
    The first ``failed_restarts`` calls of ``lux display restart`` fail.
    ``system`` is what ``uname`` answers, whichever host runs the test.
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
    environment = child_environment(PATH=f"{tmp_path}:{os.environ.get('PATH', '')}")
    terminal = "exit 1"
    python = f"echo {state}" if state else "exit 1"
    if daemon is not None:
        # The daemon's private home, and no way to the developer's supervisor.
        root = daemon.state.parents[2]
        environment.pop("DBUS_SESSION_BUS_ADDRESS", None)
        environment.pop("LUX_PTY_SOCKET", None)
        environment.update(HOME=str(root / "home"), XDG_RUNTIME_DIR=str(root))
        environment["PATH"] = f"{tmp_path}:{root / 'bin'}:/usr/bin:/bin"
        terminal = f'exec "{sys.executable}" -m punt_lux.cli "$@"'
        python = f'exec "{sys.executable}" "$@"'
    interpreter = tmp_path / "tool-python"
    interpreter.write_text(f"#!/bin/sh\n{python}\n", encoding="utf-8")
    interpreter.chmod(0o755)
    binary = tmp_path / "lux"
    binary.write_text(
        f'#!/bin/sh\n[ "$1" = terminal ] && {{ {terminal}; }}\necho "ran: $*"\n'
        f'[ "$1" = doctor ] && exit {doctor_exit}\n'
        f'[ "$1 $2" = "display restart" ] || exit 0\n'
        f'echo run >> "{tmp_path}/restarts"\n'
        f'[ "$(wc -l < "{tmp_path}/restarts")" -gt {failed_restarts} ]\n',
        encoding="utf-8",
    )
    binary.chmod(0o755)
    # Stands in for the real pgrep, so no test sees this machine's daemons.
    pgrep = tmp_path / "pgrep"
    pgrep.write_text(f'#!/bin/sh\n[ "$2" = "{running}" ]\n', encoding="utf-8")
    pgrep.chmod(0o755)
    uname = tmp_path / "uname"
    uname.write_text(f"#!/bin/sh\necho {system}\n", encoding="utf-8")
    uname.chmod(0o755)
    names = f'PLUGIN_NAME="lux"\nBINARY="{binary}"\nTOOL_PYTHON="{interpreter}"'
    program = f"{preamble}\n{names}\n{tail}"
    return subprocess.run(
        [shutil.which("sh") or "/bin/sh", "-c", program],
        capture_output=True,
        text=True,
        check=False,
        env=environment,
        stdin=subprocess.DEVNULL,
        timeout=90,
    )


def test_failed_doctor_fails_the_install(tmp_path: Path) -> None:
    result = _run_install_tail(tmp_path, doctor_exit=1)
    assert result.returncode == 1
    assert "lux doctor reported a failed check" in result.stdout
    assert "is ready!" not in result.stdout


def _run_with_slow_host(
    tmp_path: Path, *, failures: int, line: str
) -> tuple[subprocess.CompletedProcess[str], int]:
    """Verify with a doctor that prints *line* and fails *failures* times first."""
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
        env=child_environment(PATH=f"{tmp_path}:{os.environ['PATH']}"),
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
    result = _run_install_tail(
        tmp_path, doctor_exit=0, running="luxd-pty", options=_SERVICE_STEPS
    )
    assert result.returncode == 0
    last = result.stdout.rstrip().splitlines()[-1]
    assert "was not restarted" in last
    assert "Run `lux terminal restart` to update it." in last
    assert "This ends the programs in your open terminals." in last


def test_a_terminal_daemon_pgrep_does_not_list_is_named_too(tmp_path: Path) -> None:
    result = _run_install_tail(
        tmp_path, doctor_exit=0, options=_SERVICE_STEPS, state="running"
    )
    assert result.returncode == 0
    assert "The terminal daemon was not restarted." in result.stdout


def test_no_terminal_daemon_means_no_terminal_warning(tmp_path: Path) -> None:
    result = _run_install_tail(
        tmp_path, doctor_exit=0, running="luxd-hub", options=_SERVICE_STEPS
    )
    assert result.returncode == 0
    assert "terminal" not in result.stdout


_SERVICE_STEPS = "selection=none; local_display=1"
_live = pytest.mark.skipif(
    sys.platform != "linux", reason="the rig stands in for systemd"
)


def _upgrade(tmp_path: Path, rig: HandoverRig) -> subprocess.CompletedProcess[str]:
    result = _run_install_tail(
        tmp_path,
        doctor_exit=0,
        running="luxd-pty",
        options=_SERVICE_STEPS,
        daemon=rig,
    )
    print(result.stdout + result.stderr)  # the text a person reads
    assert result.returncode == 0, result.stderr
    assert "is ready!" in result.stdout
    return result


@pytest.mark.integration
@_live
def test_an_upgrade_hands_the_terminals_over(tmp_path: Path) -> None:
    with handover_rig() as rig:
        rig.new("Build")
        pids = [item["pid"] for item in rig.listed()]

        said = _upgrade(tmp_path, rig).stdout

        assert "Kept 1 terminal: Build." in said
        assert "was not restarted" not in said
        assert [item["pid"] for item in rig.listed()] == pids
        assert "SIGUSR2" not in said
        assert rig.supervised_pids == [rig.pid]


@pytest.mark.integration
@_live
def test_a_refused_hand_over_warns_and_the_install_finishes(tmp_path: Path) -> None:
    with handover_rig() as rig:
        rig.new("Build")
        pids = [item["pid"] for item in rig.listed()]
        rig.build.write_text(f"#!{sys.executable}\nraise SystemExit(3)\n")

        said = _upgrade(tmp_path, rig).stdout

        assert (
            said.rstrip()
            .splitlines()[-1]
            .endswith(
                "The terminal daemon kept its old code: the new build does not start. "
                "Your programs are still running."
            )
        )
        assert [item["pid"] for item in rig.listed()] == pids


@pytest.mark.integration
@_live
def test_a_daemon_that_cannot_hand_over_is_left_alone(tmp_path: Path) -> None:
    with handover_rig() as rig:
        rig.new("Build")
        pids = [item["pid"] for item in rig.listed()]
        (rig.state / "pty-owner.json").unlink()  # as a daemon older than this

        said = _upgrade(tmp_path, rig).stdout

        last = said.rstrip().splitlines()[-1]
        assert "was not restarted" in last
        assert "This ends the programs in your open terminals." in last
        assert [item["pid"] for item in rig.listed()] == pids
        assert rig.supervised_pids == [rig.pid]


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


def _display_commands(result: subprocess.CompletedProcess[str]) -> list[str]:
    prefix = "ran: display "
    lines = result.stdout.splitlines()
    return [line.removeprefix(prefix) for line in lines if line.startswith(prefix)]


@pytest.mark.parametrize(
    ("system", "running", "failed_restarts", "commands"),
    [
        ("Darwin", "", 0, ["install"]),
        ("Darwin", "luxd-display", 0, ["restart"]),
        ("Darwin", "luxd-display", 1, ["restart", "install", "restart"]),
        ("Linux", "", 0, ["install"]),
        ("Linux", "luxd-display", 0, ["install", "restart"]),
    ],
    ids=[
        "mac-not-running",
        "mac-running",
        "mac-running-without-a-plist",
        "linux-not-running",
        "linux-running",
    ],
)
def test_the_display_commands_each_system_needs(
    tmp_path: Path,
    system: Literal["Darwin", "Linux"],
    running: str,
    failed_restarts: int,
    commands: list[str],
) -> None:
    result = _run_install_tail(
        tmp_path,
        doctor_exit=0,
        running=running,
        options="selection=claude; local_display=1",
        failed_restarts=failed_restarts,
        system=system,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert _display_commands(result) == commands
    assert _DISPLAY_WARNING not in result.stdout


@pytest.mark.parametrize("system", ["Darwin", "Linux"])
def test_a_display_that_will_not_restart_stops_the_install(
    tmp_path: Path, system: Literal["Darwin", "Linux"]
) -> None:
    result = _run_install_tail(
        tmp_path,
        doctor_exit=0,
        running="luxd-display",
        options="selection=claude; local_display=1",
        failed_restarts=2,
        system=system,
    )
    assert result.returncode == 1
    assert "Failed to restart the display" in result.stdout
    assert "is ready!" not in result.stdout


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


_PACKAGES = "# --- Step 4: Install lux CLI ---"
_FILES = "# --- Step 5d: Set up Files ---"
_FILES_PIN = "--with-executables-from punt-lux-files==9.9.9"


# What uv 0.9 prints, wrapped as it wraps it.
_NOT_PUBLISHED = (
    "  x No solution found when resolving dependencies:\n"
    "  -> Because punt-lux-files was not found in the package registry and you\n"
    "      require punt-lux-files==9.9.9, we can conclude that your requirements\n"
    "      are unsatisfiable."
)
_NO_SUCH_VERSION = (
    "  x No solution found when resolving dependencies:\n"
    "  -> Because there is no version of\n"
    "      punt-lux-files==9.9.9 and you require punt-lux-files==9.9.9, we can\n"
    "      conclude that your requirements are unsatisfiable."
)
_NO_NETWORK = (
    "error: Request failed after 3 retries\n"
    "  Caused by: Failed to fetch: `https://pypi.org/simple/punt-lux-files/`"
)


def _install_packages(
    tmp_path: Path,
    *,
    files_refusal: str = "",
    fails_once: bool = False,
    old_uv: bool = False,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """Run the shipped package step against a stand-in ``uv``.

    A ``files_refusal`` is printed, and uv fails, when Files is asked for;
    ``fails_once`` lets the next try succeed. An ``old_uv`` lacks the option.
    """
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    step = script.split(_PACKAGES, 1)[1].split(_TRUST, 1)[0]
    calls = tmp_path / "uv-calls"
    refusal = tmp_path / "refusal"
    refusal.write_text(files_refusal)
    refuse = f'cat "{refusal}" >&2; exit 1' if files_refusal else ":"
    if fails_once:
        refuse = f'[ -e "{tmp_path}/tried" ] || {{ : > "{tmp_path}/tried"; {refuse}; }}'
    option = "--with" if old_uv else "--with-executables-from"
    if old_uv:
        refuse = "echo 'error: unexpected argument' >&2; exit 2"
    uv = tmp_path / "uv"
    uv.write_text(
        f'#!/bin/sh\nif [ "$2" = dir ]; then echo "{tmp_path}"; exit 0; fi\n'
        f'if [ "$3" = --help ]; then echo "  {option} <X>"; exit 0; fi\n'
        f'echo "$*" >> "{calls}"\n'
        f'case "$*" in *punt-lux-files*) {refuse};; esac\n'
        "echo 'Installed 4 executables' >&2\n"
    )
    for name in ("lux", "lux-files"):
        (tmp_path / name).write_text("#!/bin/sh\necho --plugins\n")
        (tmp_path / name).chmod(0o755)
    uv.chmod(0o755)
    settings = (
        "PACKAGE=punt-lux EXTRAS=display VERSION=9.9.9 PYTHON_FLAG= "
        "selection=none automatic=1"
    )
    preamble = script.split(_SETTINGS_END, 1)[0]
    result = subprocess.run(
        ["/bin/sh", "-c", f"{preamble}\n{settings}\n{step}"],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": f"{tmp_path}:/usr/bin:/bin", "HOME": str(tmp_path)},
        timeout=60,
    )
    print(result.stdout + result.stderr)  # the text a person reads
    return result, calls.read_text().splitlines()


def test_files_is_installed_into_the_same_environment(tmp_path: Path) -> None:
    result, calls = _install_packages(tmp_path)

    assert result.returncode == 0, result.stderr
    assert calls == [f"tool install --force {_FILES_PIN} punt-lux[display]==9.9.9"]
    assert "Installed 4 executables" in result.stderr  # not held back by the script
    assert "Files is not part" not in result.stdout


@pytest.mark.parametrize(
    "refusal", [_NOT_PUBLISHED, _NO_SUCH_VERSION], ids=["package", "version"]
)
def test_a_version_without_files_still_installs_lux(
    tmp_path: Path, refusal: str
) -> None:
    result, calls = _install_packages(tmp_path, files_refusal=refusal)

    assert result.returncode == 0, result.stderr
    assert calls[-1].endswith("punt-lux[display]==9.9.9")
    assert "punt-lux-files" not in calls[-1]
    assert "punt-lux-files" in result.stdout + result.stderr  # uv's own words
    assert "Files is not part of punt-lux 9.9.9" in result.stdout
    assert "lux-files install" not in result.stdout
    assert "uv tool install" not in result.stdout


def test_any_other_uv_failure_stops_the_install(tmp_path: Path) -> None:
    result, calls = _install_packages(tmp_path, files_refusal=_NO_NETWORK)

    assert result.returncode == 1
    # Tried twice, never without Files: that would remove an installed lux-files.
    assert [_FILES_PIN in call for call in calls] == [True, True]
    assert "Failed to fetch" in result.stdout + result.stderr
    assert "Failed to install punt-lux[display]==9.9.9" in result.stdout


def test_a_download_that_fails_once_still_installs_files(tmp_path: Path) -> None:
    result, calls = _install_packages(
        tmp_path, files_refusal=_NO_NETWORK, fails_once=True
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert [_FILES_PIN in call for call in calls] == [True, True]
    assert "installed without it" not in result.stdout


def test_an_older_uv_installs_lux_and_says_how_to_update(tmp_path: Path) -> None:
    result, calls = _install_packages(tmp_path, old_uv=True)

    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == ["tool install --force punt-lux[display]==9.9.9"]
    assert "Files needs a newer uv" in result.stdout
    assert "curl -LsSf https://astral.sh/uv/install.sh | sh" in result.stdout


@pytest.mark.parametrize(
    ("system", "machine", "asset"),
    [
        ("Linux", "x86_64", "lux-trust-linux-amd64"),
        ("Linux", "aarch64", "lux-trust-linux-arm64"),
        ("Darwin", "x86_64", "lux-trust-darwin-amd64"),
        ("Darwin", "arm64", "lux-trust-darwin-arm64"),
    ],
)
def test_installer_checks_and_installs_lux_trust(
    tmp_path: Path, system: str, machine: str, asset: str
) -> None:
    release = InstallerTrustAssets(
        ROOT / "install.sh", tmp_path / "assets", version="0.42.0"
    )
    release.stage(asset)

    result = _run_trust_step(tmp_path, release, system, machine)

    assert result.returncode == 0, result.stdout + result.stderr
    installed = tmp_path / "lux-trust"
    assert os.access(installed, os.X_OK)
    assert installed.read_bytes() == (release.directory / asset).read_bytes()
    assert not list(tmp_path.glob(".lux-trust.*"))


@pytest.mark.parametrize("problem", ["unavailable", "missing", "duplicate", "mismatch"])
def test_installer_preserves_existing_lux_trust_on_checksum_failure(
    tmp_path: Path, problem: str
) -> None:
    asset = "lux-trust-linux-amd64"
    release = InstallerTrustAssets(
        ROOT / "install.sh", tmp_path / "assets", version="0.42.0"
    )
    release.stage(asset)
    manifest = release.manifest
    if problem == "unavailable":
        manifest.unlink()
    elif problem == "missing":
        manifest.write_text("", encoding="utf-8")
    elif problem == "duplicate":
        manifest.write_text(manifest.read_text() * 2, encoding="utf-8")
    else:
        manifest.write_text(f"{'0' * 64}  {asset}\n", encoding="utf-8")
    installed = tmp_path / "lux-trust"
    installed.write_bytes(b"old executable")
    installed.chmod(0o755)

    result = _run_trust_step(tmp_path, release, "Linux", "x86_64")

    assert result.returncode == 1
    assert "checksum" in result.stdout.lower() or "sha-256" in result.stdout.lower()
    assert installed.read_bytes() == b"old executable"
    assert not list(tmp_path.glob(".lux-trust.*"))


@pytest.mark.parametrize("has_existing", [False, True])
def test_installer_skips_lux_trust_for_v0_41_0_without_release_assets(
    tmp_path: Path, has_existing: bool
) -> None:
    release = InstallerTrustAssets(
        ROOT / "install.sh", tmp_path / "assets", version="0.41.0"
    )
    installed = tmp_path / "lux-trust"
    if has_existing:
        installed.write_bytes(b"old executable")
        installed.chmod(0o755)

    result = _run_trust_step(tmp_path, release, "Linux", "x86_64")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Lux v0.41.0 did not ship lux-trust" in result.stdout
    assert "ran: trust local" not in result.stdout
    if has_existing:
        assert installed.read_bytes() == b"old executable"
        assert os.access(installed, os.X_OK)
    else:
        assert not installed.exists()
    assert not list(tmp_path.glob(".lux-trust.*"))


def _run_trust_step(
    tmp_path: Path,
    release: InstallerTrustAssets,
    system: str,
    machine: str,
    *,
    options: tuple[str, ...] = (),
    hostname: str | None = "hub.example",
    trust_dir: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    for marker in (
        _SETTINGS_END,
        _OPTIONS,
        _PREREQUISITES,
        _TRUST,
        _SERVICES,
        _TERMINAL,
    ):
        assert marker in script, f"install.sh lost the marker {marker!r}"
    preamble = script.split(_SETTINGS_END, 1)[0]
    step = script.split(_TRUST, 1)[1].split(_SERVICES, 1)[0]
    parse_options = script.split(_OPTIONS, 1)[1].split(_PREREQUISITES, 1)[0]
    services = ""
    if options:
        services = script.split(_SERVICES, 1)[1].split(_TERMINAL, 1)[0]
    python = "return 1" if hostname is None else f"printf '%s\\n' '{hostname}'"
    program = f"""{preamble}
VERSION=$1 bin_dir=$2
shift 2
TOOL_PYTHON=tool_python
BINARY=lux
uname() {{
    case "$1" in -s) echo {system};; -m) echo {machine};; esac
}}
pgrep() {{ return 1; }}
lux() {{ printf 'ran: lux %s\\n' "$*"; }}
tool_python() {{
    [ "$1" = -I ] && [ "$2" = -c ] || return 2
    {python}
}}
{parse_options}
{step}
{services}"""
    env = {"PATH": f"{release.directory}:/usr/bin:/bin", "HOME": str(tmp_path)}
    if trust_dir is not None:
        env["LUX_TRUST_DIR"] = str(trust_dir)
    return subprocess.run(
        [
            "/bin/sh",
            "-c",
            program,
            "test_install_sh_verify",
            release.version,
            str(tmp_path),
            *options,
        ],
        capture_output=True,
        text=True,
        check=False,
        env=env,
        timeout=10,
    )


@pytest.mark.parametrize(
    ("hostname", "trust_command"),
    [
        ("hub.example", "ran: trust local --host hub.example"),
        ("", "ran: trust local"),
        ("dev_box", "ran: trust local"),
        (None, "ran: trust local"),
    ],
)
def test_loopback_trust_precedes_daemon_registration(
    tmp_path: Path, hostname: str | None, trust_command: str
) -> None:
    release = InstallerTrustAssets(
        ROOT / "install.sh", tmp_path / "assets", version="0.42.0"
    )
    release.stage("lux-trust-linux-amd64")

    result = _run_trust_step(
        tmp_path,
        release,
        "Linux",
        "x86_64",
        options=("--plugins", "claude"),
        hostname=hostname,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert [
        line for line in result.stdout.splitlines() if line.startswith("ran: ")
    ] == [
        trust_command,
        "ran: lux hub install",
        "ran: lux display install",
    ]
    assert "Loopback mTLS ready" in result.stdout


@pytest.mark.parametrize("custom_dir", [False, True])
def test_existing_direct_trust_is_preserved_on_upgrade(
    tmp_path: Path, custom_dir: bool
) -> None:
    trust = tmp_path / ("custom-trust" if custom_dir else ".punt-labs/lux/direct")
    trust.mkdir(parents=True)
    for name in ("ca.pem", "display.pem"):
        (trust / name).write_text(name, encoding="utf-8")
    release = InstallerTrustAssets(
        ROOT / "install.sh", tmp_path / "assets", version="0.42.0"
    )
    release.stage("lux-trust-linux-amd64", local_exit=1)

    result = _run_trust_step(
        tmp_path,
        release,
        "Linux",
        "x86_64",
        options=("--plugins", "claude"),
        trust_dir=trust if custom_dir else None,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Existing Lux trust credentials found" in result.stdout
    assert "ran: trust local" not in result.stdout
    assert "ran: lux hub install" in result.stdout
    assert "ran: lux display install" in result.stdout
    assert not (trust / "loopback.json").exists()
    for name in ("ca.pem", "display.pem"):
        assert (trust / name).read_text(encoding="utf-8") == name


def test_no_display_skips_loopback_trust(tmp_path: Path) -> None:
    release = InstallerTrustAssets(
        ROOT / "install.sh", tmp_path / "assets", version="0.42.0"
    )
    release.stage("lux-trust-linux-amd64")

    result = _run_trust_step(
        tmp_path,
        release,
        "Linux",
        "x86_64",
        options=("--plugins", "claude", "--no-display"),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "ran: trust local" not in result.stdout
    assert "ran: lux hub install" in result.stdout
    assert "ran: lux display install" not in result.stdout


def test_missing_lux_trust_skips_loopback_provisioning(tmp_path: Path) -> None:
    release = InstallerTrustAssets(
        ROOT / "install.sh", tmp_path / "assets", version="0.42.0"
    )

    result = _run_trust_step(
        tmp_path, release, "Linux", "unsupported", options=("--plugins", "claude")
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "ran: trust local" not in result.stdout
    assert "ran: lux hub install" in result.stdout


def test_failed_loopback_trust_stops_before_service_registration(
    tmp_path: Path,
) -> None:
    release = InstallerTrustAssets(
        ROOT / "install.sh", tmp_path / "assets", version="0.42.0"
    )
    release.stage("lux-trust-linux-amd64", local_exit=1)

    result = _run_trust_step(
        tmp_path, release, "Linux", "x86_64", options=("--plugins", "claude")
    )

    assert result.returncode == 1, result.stdout + result.stderr
    assert "Failed to provision loopback mTLS" in result.stdout
    assert "ran: lux" not in result.stdout


@pytest.mark.parametrize(
    ("version", "options", "planned"),
    [("0.42.0", [], True), ("0.42.0", ["--no-display"], False), ("0.41.0", [], False)],
)
def test_loopback_trust_dry_run(
    tmp_path: Path, version: str, options: list[str], planned: bool
) -> None:
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    script = re.sub(
        r'^VERSION="[^"]+"$', f'VERSION="{version}"', script, count=1, flags=re.M
    )
    result = subprocess.run(
        [
            "/bin/sh",
            "-c",
            script,
            "install.sh",
            "--plugins",
            "none",
            "--dry-run",
            *options,
        ],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
        env={"PATH": "", "HOME": str(tmp_path), "UV_TOOL_BIN_DIR": str(tmp_path)},
        timeout=10,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert (_LOOPBACK_PLAN in result.stdout) is planned
    assert not list(tmp_path.iterdir())


def test_trust_install_dry_run_makes_no_writes(tmp_path: Path) -> None:
    result = subprocess.run(
        ["/bin/sh", str(ROOT / "install.sh"), "--plugins", "none", "--dry-run"],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
        env={"PATH": "", "HOME": str(tmp_path), "UV_TOOL_BIN_DIR": str(tmp_path)},
        timeout=10,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "lux-trust" in result.stdout
    assert not list(tmp_path.iterdir())


def _set_up_files(
    tmp_path: Path, binary: Path, environment: dict[str, str], *, seconds: int = 60
) -> subprocess.CompletedProcess[str]:
    """Run the shipped Files step and the closing messages."""
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    step = script.split(_FILES, 1)[1].split(_HEALTH, 1)[0]
    assert "files_seconds=60" in step
    step = step.replace("files_seconds=60", f"files_seconds={seconds}")
    done = script.split("# --- Done ---", 1)[1]
    text = (
        f"{script.split(_SETTINGS_END, 1)[0]}\nPLUGIN_NAME=lux\n"
        f'FILES_BINARY="{binary}"\n{step}\n{done}'
    )
    result = subprocess.run(
        ["/bin/sh", "-c", text],
        capture_output=True,
        text=True,
        check=False,
        env=environment,
        timeout=90,
    )
    print(result.stdout + result.stderr)  # the text a person reads
    return result


def test_a_files_that_will_not_start_names_the_command(tmp_path: Path) -> None:
    binary = tmp_path / "lux-files"
    binary.write_text("#!/bin/sh\necho 'no user manager' >&2\nexit 1\n")
    binary.chmod(0o755)

    result = _set_up_files(tmp_path, binary, {"PATH": "/usr/bin:/bin"})

    assert result.returncode == 0, result.stderr
    assert "no user manager" in result.stdout
    after = result.stdout.split("is ready!", 1)[1]
    assert "Run this installer again" in after
    assert "lux-files install" not in result.stdout  # it forgets an uninstall


@pytest.mark.skipif(sys.platform != "linux", reason="the rig stands in for systemd")
def test_a_supervisor_that_never_answers_does_not_hang_the_install(
    tmp_path: Path,
) -> None:
    with tempfile.TemporaryDirectory(prefix="lxf-", dir="/tmp") as home:
        rig = SupervisorRig(Path(home))
        rig.hang_starting()
        binary = Path(home) / ".local/bin/lux-files"

        result = _set_up_files(tmp_path, binary, rig.environment, seconds=3)

        assert result.returncode == 0, result.stderr
        assert "did not answer within 3 seconds" in result.stdout
        assert "is ready!" in result.stdout


@pytest.mark.skipif(sys.platform != "linux", reason="the rig stands in for systemd")
def test_a_second_install_leaves_an_uninstalled_files_off(tmp_path: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="lxf-", dir="/tmp") as home:
        rig = SupervisorRig(Path(home))
        binary = Path(home) / ".local/bin/lux-files"
        try:
            first = _set_up_files(tmp_path, binary, rig.environment)
            assert first.returncode == 0, first.stderr
            until(lambda: rig.is_running)
            assert rig.run("uninstall").returncode == 0

            second = _set_up_files(tmp_path, binary, rig.environment)

            assert "lux-files stays off" in second.stdout
            assert not rig.is_running
            assert rig.run("install").returncode == 0
            until(lambda: rig.is_running)
        finally:
            rig.stop()


_HOSTS = "# Older published wheels"
_WAKE = (
    "Wake is off: a click will not wake Claude Code because the download failed. "
    "Run `lux install` to try again."
)


def _install_hosts(
    tmp_path: Path, *, says: str, code: int = 0
) -> subprocess.CompletedProcess[str]:
    """Run the shipped host step to the end against a stand-in ``lux``."""
    script = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert _HOSTS in script
    message = tmp_path / "message"
    message.write_text(says + "\n", encoding="utf-8")
    binary = tmp_path / "lux"
    binary.write_text(
        f'#!/bin/sh\n[ "$1" = install ] && {{ /bin/cat "{message}"; exit {code}; }}\n'
        "echo checked\n",
        encoding="utf-8",
    )
    binary.chmod(0o755)
    names = (
        f'PLUGIN_NAME=lux BINARY="{binary}" help=--plugins automatic=0 selection=claude'
    )
    text = (
        f"{script.split(_SETTINGS_END, 1)[0]}\n{names}\n"
        f"{_HOSTS}{script.split(_HOSTS, 1)[1]}"
    )
    result = subprocess.run(
        ["/bin/sh", "-c", text],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)},
        timeout=60,
    )
    print(result.stdout + result.stderr)  # the text a person reads
    return result


def test_a_wake_warning_is_said_again_at_the_end(tmp_path: Path) -> None:
    result = _install_hosts(tmp_path, says=f"plugins: claude\n{_WAKE}")

    assert result.returncode == 0, result.stderr
    assert "plugins: claude" in result.stdout
    before, after = result.stdout.split("is ready!", 1)
    assert _WAKE in before
    assert _WAKE in after


def test_no_wake_warning_means_nothing_is_added_at_the_end(tmp_path: Path) -> None:
    result = _install_hosts(tmp_path, says="plugins: claude")

    assert result.returncode == 0, result.stderr
    assert "Wake is off" not in result.stdout


def test_a_failed_host_install_shows_why_and_stops(tmp_path: Path) -> None:
    result = _install_hosts(tmp_path, says="Lux: claude plugin failed", code=1)

    assert result.returncode == 1
    assert "Lux: claude plugin failed" in result.stdout
    assert "is ready!" not in result.stdout
