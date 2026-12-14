"""demo_stack -- an isolated Hub and Display on Xvfb that an agent can click in."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Self

import pytest

from tools.demo_stack.driver import StackDriver
from tools.demo_stack.errors import StackError
from tools.demo_stack.launcher import StackLauncher
from tools.demo_stack.process import StackProcess
from tools.demo_stack.state import ROOT_PARENT, ROOT_PREFIX, StackState
from tools.demo_stack.stopper import StackStopper

X_TOOLS = ("Xvfb", "xdotool", "import")


def _button(element_id: str, label: str, click: str) -> dict[str, object]:
    return {"kind": "button", "id": element_id, "label": label, "click": click}


DIALOG = {
    "elements": [
        {
            "kind": "dialog",
            "id": "d",
            "title": "Confirm",
            "children": [
                _button("ok", "OK", "confirm"),
                _button("cancel", "Cancel", "cancel"),
            ],
        }
    ]
}
MODAL = {
    "elements": [
        {
            "kind": "modal",
            "id": "m",
            "title": "Notice",
            "children": [{"kind": "text", "id": "t", "content": "hello"}],
        }
    ]
}


class OperatorFiles:
    """The operator's Lux files the isolated stack must never touch."""

    _hub_port: Path
    _socket: Path

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._hub_port = Path.home() / ".punt-labs" / "lux" / "hub.port"
        self._socket = Path(f"/run/user/{os.getuid()}/lux/display.sock")
        return self

    def snapshot(self) -> tuple[int | None, bool, int | None]:
        """Return (hub.port mtime, socket exists, socket mtime); None if absent."""
        return (
            self._mtime(self._hub_port),
            self._socket.exists(),
            self._mtime(self._socket),
        )

    @staticmethod
    def _mtime(path: Path) -> int | None:
        try:
            return path.lstat().st_mtime_ns
        except OSError:
            return None


@pytest.fixture
def x_tools() -> None:
    """Require Xvfb, xdotool and ImageMagick; fail in CI, skip elsewhere."""
    missing = [t for t in X_TOOLS if shutil.which(t) is None]
    if not missing:
        return
    reason = f"demo stack needs {', '.join(missing)} on PATH"
    if os.environ.get("CI"):
        pytest.fail(f"{reason}; the CI integration job must install them")
    pytest.skip(reason)


@pytest.fixture
def stack(
    x_tools: None, tmp_path: Path
) -> Iterator[tuple[StackState, Path, tuple[int | None, bool, int | None]]]:
    """Start a stack; yield it with its state path and the operator snapshot."""
    before = OperatorFiles().snapshot()
    state_path = tmp_path / "state.json"
    state = StackLauncher(state_path).start()
    try:
        yield state, state_path, before
    finally:
        if state_path.exists():
            StackStopper(state_path).stop()


def test_load_without_a_stack_names_the_fix(tmp_path: Path) -> None:
    with pytest.raises(StackError, match="make demo-stack"):
        StackState.load(tmp_path / "absent.json")


@pytest.mark.parametrize("content", ["not json", "{}", '{"root": 3}'])
def test_load_of_a_corrupt_file_is_a_stack_error(tmp_path: Path, content: str) -> None:
    path = tmp_path / "state.json"
    path.write_text(content)
    with pytest.raises(StackError, match="unreadable"):
        StackState.load(path)


def test_env_points_every_lux_path_into_the_stack_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("LUX_SOCKET", "/run/user/1000/lux/display.sock")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    env = StackState(tmp_path, ":7", 1234).env()
    assert env["HOME"] == str(tmp_path / "home")
    assert env["LUX_SOCKET"] == str(tmp_path / "run" / "display.sock")
    assert env["XDG_RUNTIME_DIR"] == str(tmp_path / "run")
    assert env["DISPLAY"] == ":7"
    assert "WAYLAND_DISPLAY" not in env


def test_a_deleted_executable_suffix_does_not_change_identity() -> None:
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        real = StackProcess.of(sleeper.pid).to_json()
        suffixed = StackProcess.from_json({**real, "exe": f"{real['exe']} (deleted)"})
        swapped = StackProcess.from_json({**real, "exe": "/bin/other"})
        assert suffixed.identity() == "same"
        assert swapped.identity() == "exe-changed"
    finally:
        sleeper.kill()
        sleeper.wait()


def test_terminate_kills_the_group_after_its_leader_exited() -> None:
    code = (
        "import subprocess, sys; "
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])"
    )
    leader = subprocess.Popen([sys.executable, "-c", code], start_new_session=True)
    leader.wait()
    group = StackProcess(leader.pid, 0, "")
    assert group.group_alive()
    assert group.terminate()
    assert not group.group_alive()


def test_stop_succeeds_when_the_root_is_already_gone(tmp_path: Path) -> None:
    root = Path(tempfile.mkdtemp(prefix=ROOT_PREFIX, dir=ROOT_PARENT))
    state_path = tmp_path / "state.json"
    StackState(root).save(state_path)
    shutil.rmtree(root)
    assert StackStopper(state_path).stop() == []
    assert not state_path.exists()


def test_stop_refuses_a_root_outside_tmp_lux_demo(tmp_path: Path) -> None:
    state_path = tmp_path / "state.json"
    StackState(tmp_path / "precious").save(state_path)
    (tmp_path / "precious").mkdir()
    with pytest.raises(StackError, match="not a /tmp/lux-demo-"):
        StackStopper(state_path).stop()
    assert (tmp_path / "precious").is_dir()


def test_stop_skips_a_pid_that_is_not_the_recorded_process(tmp_path: Path) -> None:
    root = Path(tempfile.mkdtemp(prefix=ROOT_PREFIX, dir=ROOT_PARENT))
    stranger = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        start_new_session=True,
    )
    try:
        real = StackProcess.of(stranger.pid)
        recorded = real.to_json()
        recorded["start"] = int(str(recorded["start"])) + 1
        forged = StackProcess.from_json(recorded)
        state_path = tmp_path / "state.json"
        StackState(root, ":9", 1).with_process("hub", forged).save(state_path)
        with pytest.raises(StackError, match="skipped"):
            StackStopper(state_path).stop()
        assert stranger.poll() is None
        assert state_path.exists()
    finally:
        stranger.kill()
        stranger.wait()
        shutil.rmtree(root, ignore_errors=True)


@pytest.mark.integration
def test_a_child_that_exits_early_leaves_nothing_running_and_keeps_logs(
    x_tools: None, tmp_path: Path
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    hub = bin_dir / "luxd-hub"
    hub.write_text(
        f"#!{sys.executable}\nprint('boom: cannot bind')\nraise SystemExit(3)\n"
    )
    hub.chmod(0o755)
    state_path = tmp_path / "state.json"
    launcher = StackLauncher(state_path, bin_dir)
    try:
        with pytest.raises(StackError, match="boom: cannot bind"):
            launcher.start()
        assert (launcher.state.root / "hub.log").is_file()
        assert not state_path.exists()
        assert all(child.poll() is not None for child in launcher.children)
        assert not any(Path(f"/proc/{c.pid}").exists() for c in launcher.children)
    finally:
        shutil.rmtree(launcher.state.root, ignore_errors=True)


@pytest.mark.integration
def test_start_records_every_child_so_stop_can_find_them(
    stack: tuple[StackState, Path, tuple[int | None, bool, int | None]],
) -> None:
    state, state_path, _ = stack
    assert set(StackState.load(state_path).processes) == {"xvfb", "hub", "display"}
    assert set(state.processes) == {"xvfb", "hub", "display"}


@pytest.mark.integration
def test_cancel_click_reaches_the_isolated_hub(
    stack: tuple[StackState, Path, tuple[int | None, bool, int | None]],
    tmp_path: Path,
) -> None:
    state, _, _ = stack
    elements = tmp_path / "dialog.json"
    elements.write_text(json.dumps(DIALOG))
    driver = StackDriver(state)
    driver.show("demo-dialog", elements)
    driver.click_element("demo-dialog", "cancel", expect_event=True)

    events = json.loads(driver.events(10))["events"]
    assert [(e["element_id"], e["event_kind"]) for e in events] == [
        ("cancel", "button_clicked")
    ]
    assert json.loads(driver.scenes())["scenes"] == []


@pytest.mark.integration
def test_escape_on_a_modal_reaches_the_hub(
    stack: tuple[StackState, Path, tuple[int | None, bool, int | None]],
    tmp_path: Path,
) -> None:
    state, _, _ = stack
    elements = tmp_path / "modal.json"
    elements.write_text(json.dumps(MODAL))
    driver = StackDriver(state)
    driver.show("demo-modal", elements)
    driver.key("Escape", expect_event=True)
    events = json.loads(driver.events(10))["events"]
    assert [(e["element_id"], e["event_kind"]) for e in events] == [
        ("m", "modal_closed")
    ]


@pytest.mark.integration
def test_click_that_reaches_no_control_fails_with_expect_event(
    stack: tuple[StackState, Path, tuple[int | None, bool, int | None]],
) -> None:
    state, _, _ = stack
    with pytest.raises(StackError, match="no new event"):
        StackDriver(state).click(1200, 780, expect_event=True)


@pytest.mark.integration
def test_stack_is_isolated_from_the_operators_lux(
    stack: tuple[StackState, Path, tuple[int | None, bool, int | None]],
    tmp_path: Path,
) -> None:
    state, _, before = stack
    # Both daemons rewrite their own environ (process-title), so /proc/<pid>/environ
    # is blank; prove the isolation by the files and windows each one made.
    port_file = state.home / ".punt-labs" / "lux" / "hub.port"
    assert port_file.read_text().strip() == str(state.hub_port)
    assert state.socket.is_socket()
    assert state.socket.is_relative_to(state.root)
    assert state.home != Path.home()
    window, _ = StackDriver(state).window()  # the Display's window, on the stack's X
    assert window.isdigit()
    elements = tmp_path / "dialog.json"
    elements.write_text(json.dumps(DIALOG))
    driver = StackDriver(state)
    driver.show("demo-dialog", elements)
    driver.click_element("demo-dialog", "cancel", expect_event=True)
    assert OperatorFiles().snapshot() == before


@pytest.mark.integration
def test_screenshot_writes_a_png(
    stack: tuple[StackState, Path, tuple[int | None, bool, int | None]],
    tmp_path: Path,
) -> None:
    state, _, _ = stack
    out = StackDriver(state).screenshot(tmp_path / "shot.png")
    assert out.read_bytes().startswith(b"\x89PNG")


@pytest.mark.integration
def test_stop_leaves_nothing_running(
    stack: tuple[StackState, Path, tuple[int | None, bool, int | None]],
) -> None:
    state, state_path, _ = stack
    processes = dict(state.processes)
    StackStopper(state_path).stop()
    assert not state.root.exists()
    assert not state_path.exists()
    for name, process in processes.items():
        assert process.is_gone(), f"{name} (pid {process.pid}) still running"
