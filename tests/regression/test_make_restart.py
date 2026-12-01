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
    before: int | None = 101,
    after: int | None = 102,
    node_change: str = "none",
    fail: str = "",  # a lux command line that exits 1
    extra_env: dict[str, str] | None = None,
) -> _Run:
    extra_env = extra_env or {}
    calls = tmp_path / "calls"
    lux = tmp_path / "lux"
    lux.write_text(
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$LUX_CALLS"\n'
        '[ "$*" = "$LUX_FAIL" ] && exit 1\nexit 0\n'
    )
    lux.chmod(0o700)
    uv = tmp_path / "uv"
    uv.write_text(
        '#!/bin/sh\n[ "$#" = 6 ] && [ "$1" = run ] && [ "$5" = python ] || exit 99\n'
        'exec "$PYTEST_PYTHON" "$PTY_TEST_ENTRY" "$6"\n'
    )
    uv.chmod(0o700)
    entry = tmp_path / "entry.py"
    entry.write_text(
        "import os, runpy, sys\n"
        "from argparse import ArgumentParser\n"
        "from itertools import count\n"
        "from pathlib import Path\n"
        "from types import SimpleNamespace\n"
        "from unittest.mock import Mock\n"
        "from punt_lux.kernel.home_paths import LuxHome\n"
        "from punt_lux.pty.entry_runtime import DaemonOptions\n"
        "script = sys.argv[1]\n"
        "sys.argv = [script]\n"
        "main = runpy.run_path(script)['main']\n"
        "owner = Mock()\n"
        "before = int(os.environ['PTY_BEFORE_PID']) or None\n"
        "after = int(os.environ['PTY_AFTER_PID']) or None\n"
        "node_change = os.environ['PTY_NODE_CHANGE']\n"
        "root = Path(os.environ['HOME']) / 'alternate-lux-root'\n"
        "LuxHome.resolve = classmethod(lambda cls: cls(root))\n"
        "expected = DaemonOptions.parse(ArgumentParser()).socket\n"
        "expected.parent.mkdir(parents=True)\n"
        "if node_change != 'appear':\n"
        "    expected.touch()\n"
        "replacement = expected.with_suffix('.new')\n"
        "replacement.touch()\n"
        "def sleep(_):\n"
        "    if node_change == 'metadata':\n"
        "        expected.chmod(0o600)\n"
        "    can_replace = node_change in {'replace', 'appear', 'rebind'}\n"
        "    if can_replace and replacement.exists():\n"
        "        replacement.replace(expected)\n"
        "def pid():\n"
        "    reads = owner.return_value.pid.call_count\n"
        "    if reads == 1:\n"
        "        return before\n"
        "    if reads == 2 and node_change == 'race':\n"
        "        replacement.replace(expected)\n"
        "        return 101  # The peer was read just before the old node went away.\n"
        "    if node_change == 'rebind' and not replacement.exists():\n"
        "        expected.unlink(missing_ok=True)\n"
        "        return 102  # The candidate vanished after the peer read.\n"
        "    if replacement.exists() and node_change in {'replace', 'appear'}:\n"
        "        return before\n"
        "    return after\n"
        "owner.return_value.pid.side_effect = pid\n"
        "clock = SimpleNamespace(monotonic=count().__next__, sleep=sleep)\n"
        "main.__globals__.update(SocketOwner=owner, time=clock, _WAIT_SECONDS=3)\n"
        "result = main()\n"
        "if owner.called:\n"
        "    owner.assert_called_once_with(expected)\n"
        "raise SystemExit(result)\n"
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
    monkeypatch.setenv("PTY_BEFORE_PID", str(before or 0))
    monkeypatch.setenv("PTY_AFTER_PID", str(after or 0))
    monkeypatch.setenv("PTY_NODE_CHANGE", node_change)
    monkeypatch.setenv("PTY_TEST_ENTRY", str(entry))
    monkeypatch.setenv("PYTEST_PYTHON", sys.executable)
    monkeypatch.setenv("LUX_FAIL", fail)
    # A developer's own Lux terminal exports this; the recipe refuses to run there.
    monkeypatch.delenv("LUX_PTY_SOCKET", raising=False)
    monkeypatch.delenv("LUX_IN_TERMINAL", raising=False)
    for name, value in extra_env.items():
        monkeypatch.setenv(name, value)

    result = subprocess.run(
        ["/usr/bin/make", "-o", "install", "restart"],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    return _Run(result, calls, probe, restart, registration)


@pytest.mark.parametrize(
    "installed,running,pty_exit_code,before,after,node_change,error",
    [
        (False, False, 0, None, None, "none", ""),
        (True, False, 0, None, None, "none", ""),
        (True, False, 0, 101, None, "none", "answers on its socket (pid 101)"),
        (True, True, 0, 101, 102, "replace", ""),
        (True, True, 1, 101, None, "none", "luxd-pty restart failed"),
        (False, True, 0, 101, None, "none", "luxd-pty is not installed"),
        (True, True, 0, 101, None, "replace", "luxd-pty did not come back"),
        (True, True, 0, 101, 101, "none", "luxd-pty did not come back"),
        (True, True, 0, None, 101, "none", "luxd-pty did not come back"),
        (True, True, 0, None, 101, "metadata", "luxd-pty did not come back"),
        (True, True, 0, None, 102, "replace", ""),
        (True, True, 0, None, 102, "appear", ""),
        (True, True, 0, None, None, "replace", "luxd-pty did not come back"),
        (True, True, 0, None, None, "race", "luxd-pty did not come back"),
        (True, True, 0, None, None, "rebind", "luxd-pty did not come back"),
    ],
    ids=[
        "absent",
        "stopped",
        "running-outside-the-supervisor",
        "ready",
        "restart-failed",
        "missing-config",
        "not-ready",
        "same-pid",
        "same-socket-with-unknown-owner",
        "same-socket-with-changed-permissions",
        "new-socket-with-unknown-owner",
        "missing-previous-socket",
        "changed-socket-without-listener",
        "old-peer-read-before-unready-rebind",
        "candidate-disappears-during-probe",
    ],
)
def test_make_restart_restarts_pty_and_surfaces_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed: bool,
    running: bool,
    pty_exit_code: int,
    before: int | None,  # Simulates a missing prior peer credential.
    after: int | None,  # Simulates no readable replacement peer.
    node_change: str,
    error: str,
) -> None:
    run = _run_make_restart(
        tmp_path,
        monkeypatch,
        installed=installed,
        running=running,
        pty_exit_code=pty_exit_code,
        before=before,
        after=after,
        node_change=node_change,
    )
    result, probe, restart, registration = (
        run.result,
        run.probe,
        run.restart,
        run.registration,
    )
    # luxd-pty restarts first so no Display ever talks to an older daemon; a
    # failed pty step stops the recipe before the Hub and Display restart.
    expected = [probe]
    if running and installed:
        expected.append(restart)
    if not error:
        expected += ["hub restart", "display restart"]
    assert run.called == expected
    if error:
        assert result.returncode != 0
        assert error in result.stderr
    else:
        assert result.returncode == 0, result.stderr
        if not running:
            assert "skipping restart" in result.stdout
        else:
            assert "luxd-pty restarted." in result.stdout
    assert registration.exists() == installed


@pytest.mark.parametrize(
    "fail,left_running,recovery",
    [
        ("hub restart", ["hub restart"], "lux hub restart && lux display restart"),
        (
            "display restart",
            ["hub restart", "display restart"],
            "run 'lux display restart'",
        ),
    ],
    ids=["hub-fails", "display-fails"],
)
def test_a_failed_later_step_says_what_state_is_left(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fail: str,
    left_running: list[str],
    recovery: str,
) -> None:
    run = _run_make_restart(tmp_path, monkeypatch, fail=fail)
    assert run.called == [run.probe, run.restart, *left_running]
    assert run.result.returncode != 0
    assert "already restarted" in run.result.stderr
    assert recovery in run.result.stderr


def test_make_restart_does_not_refuse_for_the_displays_socket_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run_make_restart(
        tmp_path, monkeypatch, extra_env={"LUX_PTY_SOCKET": "/tmp/lux-pty.sock"}
    )
    assert "from outside a Lux terminal" not in run.result.stderr


def test_make_restart_names_the_marker_it_refuses_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run_make_restart(tmp_path, monkeypatch, extra_env={"LUX_IN_TERMINAL": "1"})
    assert run.called == []
    assert run.result.returncode != 0
    assert "from outside a Lux terminal" in run.result.stderr
    assert "LUX_IN_TERMINAL" in run.result.stderr


def test_make_restart_refuses_in_a_shell_that_holds_the_supervised_socket(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A shell from a daemon started before the marker existed has no marker."""
    # The harness entry point roots the supervised daemon under the home directory.
    own_socket = tmp_path / "alternate-lux-root" / "pty" / "luxd-pty.sock"
    run = _run_make_restart(
        tmp_path, monkeypatch, extra_env={"LUX_PTY_SOCKET": str(own_socket)}
    )
    assert run.called == []
    assert run.result.returncode != 0
    assert "from outside a Lux terminal" in run.result.stderr


def test_make_restart_keeps_working_with_an_override_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _run_make_restart(
        tmp_path, monkeypatch, extra_env={"LUX_PTY_SOCKET": str(tmp_path / "x.sock")}
    )
    assert "from outside a Lux terminal" not in run.result.stderr
    assert run.result.returncode == 0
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


def test_socket_identity_changes_when_the_node_is_touched(tmp_path: Path) -> None:
    identity = _restart_terminal_module()._socket_identity
    node = tmp_path / "pty.sock"
    node.touch()
    before = identity(node)
    os.utime(node, ns=(1, 1))
    assert identity(node) != before
    assert identity(tmp_path / "absent.sock") is None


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
