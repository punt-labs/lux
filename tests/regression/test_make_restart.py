"""Exercise the restart recipe without installing or stopping local services."""

from __future__ import annotations

import importlib.util
import os
import platform
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import pytest

pytest.importorskip("pyghostty")

from tests.pty.handover_rig import HandoverRig, handover_rig

_REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class _Run:
    result: subprocess.CompletedProcess[str]
    calls: Path
    probe: str
    restart: str
    registration: Path

    @property
    def called(self) -> list[str]:
        return self.calls.read_text().splitlines() if self.calls.exists() else []


def _run_make_restart(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    installed: bool = True,
    running: bool = True,
    pty_exit_code: int = 0,
    pid: int | None = None,  # Nothing serves the socket.
    fail: str = "",  # a lux command line that exits 1
    extra_env: dict[str, str] | None = None,
    target: str = "restart",
) -> _Run:
    extra_env = extra_env or {}
    calls = tmp_path / "calls"
    lux = tmp_path / "lux"
    lux.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$LUX_CALLS"\n'
        '[ "$*" = "$LUX_FAIL" ] && exit 1\nexit 0\n'
    )
    lux.chmod(0o700)
    files = tmp_path / "lux-files"
    files.write_text(
        '#!/bin/sh\nprintf "lux-files %s\\n" "$*" >> "$LUX_CALLS"\n'
        '[ "lux-files $*" = "$LUX_FAIL" ] && exit 1\nexit 0\n'
    )
    files.chmod(0o700)
    uv = tmp_path / "uv"
    uv.write_text(
        '#!/bin/sh\n[ "$#" = 6 ] && [ "$1" = run ] && [ "$5" = python ] || exit 99\n'
        'exec "$PYTEST_PYTHON" "$PTY_TEST_ENTRY" "$6"\n'
    )
    uv.chmod(0o700)
    entry = tmp_path / "entry.py"
    entry.write_text(
        "import os, runpy, sys\n"
        "from pathlib import Path\n"
        "from punt_lux.kernel.home_paths import LuxHome\n"
        "from punt_lux.kernel.socket_owner import SocketOwner\n"
        "from punt_lux.service.daemon_replacement import DaemonReplacement\n"
        "script = sys.argv[1]\n"
        "sys.argv = [script]\n"
        "root = Path(os.environ['HOME']) / 'alternate-lux-root'\n"
        "LuxHome.resolve = classmethod(lambda cls: cls(root))\n"
        "expected = root / 'pty' / 'luxd-pty.sock'\n"
        "expected.parent.mkdir(parents=True)\n"
        "expected.touch()\n"
        "def pid(self):\n"
        "    assert self._path == expected, self._path\n"
        "    old = int(os.environ['PTY_PID'])\n"
        "    calls = Path(os.environ['LUX_CALLS'])\n"
        "    said = calls.read_text() if calls.exists() else ''\n"
        "    if ('restart luxd-pty' in said or 'kickstart' in said) and "
        "os.environ['PTY_COMES_BACK'] == 'yes':\n"
        "        return old - 1\n"
        "    return old or None\n"
        "SocketOwner.pid = pid\n"
        "DaemonReplacement.WAIT_S = 0.5\n"
        "runpy.run_path(script, run_name='__main__')\n"
    )
    if platform.system() == "Darwin":
        supervisor = tmp_path / "launchctl"
        registration = tmp_path / "Library/LaunchAgents/com.punt-labs.luxd-pty.plist"
        probe = "list com.punt-labs.luxd-pty"
        restart = f"kickstart -k gui/{os.getuid()}/com.punt-labs.luxd-pty"
    else:
        supervisor = tmp_path / "systemctl"
        registration = tmp_path / ".config/systemd/user/luxd-pty.service"
        probe = "--user is-active luxd-pty"
        restart = "--user restart luxd-pty"
    supervisor.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$LUX_CALLS"\n'
        'if [ "$1" = list ] || [ "$2" = is-active ]; then\n'
        '    if [ "$PTY_RUNNING" = yes ]; then echo active; exit 0; fi\n'
        "    echo inactive; exit 3\n"
        'fi\nexit "$PTY_EXIT_CODE"\n'
    )
    supervisor.chmod(0o700)
    if installed:
        registration.parent.mkdir(parents=True)
        registration.touch()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("LUX_CALLS", str(calls))
    monkeypatch.setenv("PTY_RUNNING", "yes" if running else "no")
    monkeypatch.setenv("PTY_EXIT_CODE", str(pty_exit_code))
    monkeypatch.setenv("PTY_PID", str(pid or 0))
    monkeypatch.setenv("PTY_TEST_ENTRY", str(entry))
    monkeypatch.setenv("PYTEST_PYTHON", sys.executable)
    monkeypatch.setenv("LUX_FAIL", fail)
    monkeypatch.setenv("PTY_COMES_BACK", "yes")
    # A developer's own Lux terminal exports this; the recipe refuses to run there.
    monkeypatch.delenv("LUX_PTY_SOCKET", raising=False)
    monkeypatch.delenv("LUX_IN_TERMINAL", raising=False)
    for name, value in extra_env.items():
        monkeypatch.setenv(name, value)

    result = subprocess.run(
        ["/usr/bin/make", "-o", "install", target],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    return _Run(result, calls, probe, restart, registration)


# No process has this pid, so no real program is ever counted as the daemon's.
_NO_SUCH_PID = 999_999_999


@pytest.mark.parametrize(
    "installed,running,pty_exit_code,pid,error",
    [
        (False, False, 0, None, ""),
        (True, False, 0, None, ""),
        (True, False, 0, 101, "answers on its socket (pid 101)"),
        (True, True, 0, _NO_SUCH_PID, ""),
        (True, True, 1, _NO_SUCH_PID, "luxd-pty restart failed"),
        (False, True, 0, _NO_SUCH_PID, "luxd-pty is not installed"),
    ],
    ids=[
        "absent",
        "stopped",
        "running-outside-the-supervisor",
        "ready",
        "restart-failed",
        "missing-config",
    ],
)
def test_make_restart_restarts_pty_and_surfaces_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed: bool,
    running: bool,
    pty_exit_code: int,
    pid: int | None,  # Nothing serves the socket.
    error: str,
) -> None:
    run = _run_make_restart(
        tmp_path,
        monkeypatch,
        installed=installed,
        running=running,
        pty_exit_code=pty_exit_code,
        pid=pid,
    )
    # luxd-pty restarts first so no Display ever talks to an older daemon; a
    # failed pty step stops the recipe before the Hub and Display restart.
    # A running service is asked about twice: by the recipe, then by the restart.
    expected = [run.probe, run.probe] if running else [run.probe]
    if running and installed:
        expected.append(run.restart)
    if not error:
        expected += ["hub restart", "display restart", "lux-files restart"]
    assert run.called == expected
    if error:
        assert run.result.returncode != 0
        assert "The Hub and Display were not restarted." in run.result.stderr
        assert error in run.result.stderr
    else:
        assert run.result.returncode == 0, run.result.stderr
        said = "luxd-pty restarted." if running else "skipping restart"
        assert said in run.result.stdout
    assert run.registration.exists() == installed


@pytest.mark.parametrize(
    "fail,left_running,recovery",
    [
        ("hub restart", ["hub restart"], "lux hub restart && lux display restart"),
        (
            "display restart",
            ["hub restart", "display restart"],
            "run 'lux display restart'",
        ),
        (
            "lux-files restart",
            ["hub restart", "display restart", "lux-files restart"],
            "run 'lux-files restart'",
        ),
    ],
    ids=["hub-fails", "display-fails", "files-fails"],
)
def test_a_failed_later_step_says_what_state_is_left(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fail: str,
    left_running: list[str],
    recovery: str,
) -> None:
    run = _run_make_restart(tmp_path, monkeypatch, pid=_NO_SUCH_PID, fail=fail)
    assert run.called == [run.probe, run.probe, run.restart, *left_running]
    assert run.result.returncode != 0
    assert "already restarted" in run.result.stderr
    assert recovery in run.result.stderr


def test_make_reload_restarts_files_after_the_hub(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run_make_restart(tmp_path, monkeypatch, target="reload")
    assert run.result.returncode == 0, run.result.stderr
    assert run.called == ["hub restart", "lux-files restart"]


def test_no_new_terminal_service_stops_the_recipe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run_make_restart(
        tmp_path,
        monkeypatch,
        pid=_NO_SUCH_PID,
        extra_env={"PTY_COMES_BACK": "no"},
    )
    assert run.called == [run.probe, run.probe, run.restart]
    assert run.result.returncode != 0
    assert "The Hub and Display were not restarted." in run.result.stderr
    assert "Ended 0 terminals. The new terminal service did not" in run.result.stderr


_REFUSAL = "This would end the terminal you are typing in."


@pytest.mark.parametrize(
    "variable,value",
    [
        ("LUX_IN_TERMINAL", "1"),
        # A shell from a daemon older than the marker holds only its socket.
        ("LUX_PTY_SOCKET", "{home}/alternate-lux-root/pty/luxd-pty.sock"),
        ("LUX_PTY_SOCKET", "{home}/alternate-lux-root//pty/../pty/luxd-pty.sock"),
    ],
    ids=["marker", "socket", "socket-spelled-otherwise"],
)
def test_a_restart_that_ends_programs_is_refused_inside_its_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    run = _run_make_restart(
        tmp_path,
        monkeypatch,
        pid=_NO_SUCH_PID,
        extra_env={variable: value.format(home=tmp_path)},
    )
    assert run.called == [run.probe, run.probe]
    assert run.result.returncode != 0
    assert _REFUSAL in run.result.stderr


def test_make_restart_keeps_working_with_an_override_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The restart acts on the supervised daemon, not the Display's override."""
    run = _run_make_restart(
        tmp_path,
        monkeypatch,
        pid=_NO_SUCH_PID,
        extra_env={"LUX_PTY_SOCKET": str(tmp_path / "x.sock")},
    )
    assert run.result.returncode == 0, run.result.stderr
    assert run.restart in run.called


def _restart_terminal_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "restart_terminal_under_test", _REPO_ROOT / "scripts" / "restart_terminal.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_guard_matches_a_symlinked_spelling(tmp_path: Path) -> None:
    module = _restart_terminal_module()
    node = tmp_path / "real" / "luxd-pty.sock"
    node.parent.mkdir()
    node.touch()
    (tmp_path / "link").symlink_to(node.parent)
    assert module._same_node(tmp_path / "link" / node.name, node)


def test_the_guard_matches_a_dotdot_spelling(tmp_path: Path) -> None:
    module = _restart_terminal_module()
    node = tmp_path / "real" / "luxd-pty.sock"
    node.parent.mkdir()
    node.touch()
    assert module._same_node(tmp_path / "real" / ".." / "real" / node.name, node)


def test_the_guard_matches_a_doubled_slash_spelling(tmp_path: Path) -> None:
    module = _restart_terminal_module()
    node = tmp_path / "real" / "luxd-pty.sock"
    node.parent.mkdir()
    node.touch()
    assert module._same_node(Path("//" + str(node).lstrip("/")), node)


def test_the_guard_does_not_match_another_node_and_resolves_missing_ones(
    tmp_path: Path,
) -> None:
    module = _restart_terminal_module()
    one, two = tmp_path / "one", tmp_path / "two"
    one.touch()
    two.touch()
    assert not module._same_node(one, two)
    (tmp_path / "gone").symlink_to(tmp_path / "missing")
    assert module._same_node(tmp_path / "gone", tmp_path / "missing")


def _make_restart_beside(
    rig: HandoverRig, tmp_path: Path, **shell: str
) -> subprocess.CompletedProcess[str]:
    """Run the recipe as the owner of the rig's private daemon would."""
    root = rig.state.parents[2]
    tools = tmp_path / "tools"
    tools.mkdir()
    scripts = {
        "uv": f'#!/bin/sh\nexec "{sys.executable}" "$6"\n',
        "lux": f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{tmp_path / "calls"}"\n',
        "lux-files": "#!/bin/sh\nexit 0\n",
        # The rig's systemctl only restarts; the recipe also asks if it is active.
        "systemctl": "#!/bin/sh\n"
        '[ "$2" = is-active ] && { echo active; exit 0; }\n'
        f'exec "{root / "bin" / "systemctl"}" "$@"\n',
    }
    for name, body in scripts.items():
        (tools / name).write_text(body)
        (tools / name).chmod(0o700)
    environment = {
        "HOME": str(root / "home"),
        "PATH": f"{tools}:/usr/bin:/bin",
        "XDG_RUNTIME_DIR": str(root),
        "PYTHONPATH": str(_REPO_ROOT),
        **shell,
    }
    return subprocess.run(
        ["/usr/bin/make", "-o", "install", "restart"],
        cwd=_REPO_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _hub_and_display(tmp_path: Path) -> list[str]:
    calls = tmp_path / "calls"
    return calls.read_text().splitlines() if calls.exists() else []


_live = pytest.mark.skipif(
    sys.platform != "linux", reason="the rig stands in for systemd"
)


@pytest.mark.integration
@_live
def test_make_restart_keeps_a_running_terminal_from_inside_it(tmp_path: Path) -> None:
    with handover_rig() as rig:
        rig.new("Build")
        pids = [item["pid"] for item in rig.listed()]

        said = _make_restart_beside(rig, tmp_path, LUX_IN_TERMINAL="1")

        assert said.returncode == 0, said.stdout + said.stderr
        assert said.stdout == "Kept 1 terminal: Build.\n"
        assert [item["pid"] for item in rig.listed()] == pids
        assert _hub_and_display(tmp_path) == ["hub restart", "display restart"]


@pytest.mark.integration
@_live
def test_a_refused_hand_over_stops_make_restart_and_says_why_last(
    tmp_path: Path,
) -> None:
    with handover_rig() as rig:
        rig.new("Build")
        pids = [item["pid"] for item in rig.listed()]
        rig.build.write_text(f"#!{sys.executable}\nraise SystemExit(3)\n")

        said = _make_restart_beside(rig, tmp_path)

        assert said.returncode != 0
        printed = [line for line in said.stderr.splitlines() if "make:" not in line]
        assert printed == [
            "The Hub and Display were not restarted.",
            (
                "The terminal daemon kept its old code: the new build does not "
                "start. Your programs are still running."
            ),
        ]
        assert [item["pid"] for item in rig.listed()] == pids
        assert _hub_and_display(tmp_path) == []
