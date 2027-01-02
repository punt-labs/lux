"""demo_stack -- an isolated Hub and Display on Xvfb that an agent can click in."""

from __future__ import annotations

import errno
import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Literal, Self

import pytest

from tools.demo_stack.driver import StackDriver
from tools.demo_stack.errors import StackError, StackInterruptedError
from tools.demo_stack.launcher import StackLauncher
from tools.demo_stack.lock import StackLock
from tools.demo_stack.process import StackProcess
from tools.demo_stack.state import PROCESS_ORDER, ROOT_PARENT, ROOT_PREFIX, StackState
from tools.demo_stack.stopper import StackStopper

X_TOOLS = ("Xvfb", "xdotool", "import")
needs_proc = pytest.mark.skipif(
    sys.platform != "linux", reason="the demo stack identifies children through /proc"
)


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
    """Require Xvfb, xdotool and ImageMagick; fail in Linux CI, skip elsewhere."""
    if sys.platform != "linux":
        pytest.skip("The isolated demo stack requires Linux /proc (PL-2885)")
    missing = [t for t in X_TOOLS if shutil.which(t) is None]
    if not missing:
        return
    reason = f"demo stack needs {', '.join(missing)} on PATH"
    if os.environ.get("CI") and sys.platform == "linux":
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
    monkeypatch.setenv("DEMO_OWNED_FRAME_GRACE_SECONDS", "1")
    env = StackState(tmp_path, ":7", 1234).env()
    assert env["LUX_OWNED_FRAME_GRACE_SECONDS"] == "1"
    assert env["HOME"] == str(tmp_path / "home")
    assert env["LUX_SOCKET"] == str(tmp_path / "run" / "display.sock")
    assert env["XDG_RUNTIME_DIR"] == str(tmp_path / "run")
    assert env["DISPLAY"] == ":7"
    assert "WAYLAND_DISPLAY" not in env


@needs_proc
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


@needs_proc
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


# The main thread ends and leaves a zombie in /proc while another keeps the
# process, and every socket it holds, alive.
_OUTLIVED_BY_A_THREAD = """
import ctypes, sys, threading, time
threading.Thread(target=time.sleep, args=(60,)).start()
sys.stdin.readline()
ctypes.CDLL(None).pthread_exit(None)
"""


@needs_proc
def test_a_process_is_not_gone_while_any_of_its_threads_runs() -> None:
    child = subprocess.Popen(
        [sys.executable, "-c", _OUTLIVED_BY_A_THREAD],
        stdin=subprocess.PIPE,
        start_new_session=True,
    )
    try:
        process = StackProcess.of(child.pid)
        assert child.stdin is not None
        child.stdin.write(b"\n")
        child.stdin.close()
        stat = Path(f"/proc/{child.pid}/stat")
        deadline = time.monotonic() + 10
        while stat.read_text().rsplit(")", 1)[1].split()[0] != "Z":
            assert time.monotonic() < deadline, "the main thread never ended"
            time.sleep(0.01)
        assert not process.is_gone()
        assert process.group_alive()
        assert process.identity() == "same"
        assert process.terminate()
        assert process.is_gone()
    finally:
        child.kill()
        child.wait()


@needs_proc
def test_stop_succeeds_when_the_root_is_already_gone(tmp_path: Path) -> None:
    root = Path(tempfile.mkdtemp(prefix=ROOT_PREFIX, dir=ROOT_PARENT))
    state_path = tmp_path / "state.json"
    StackState(root).save(state_path)
    shutil.rmtree(root)
    assert StackStopper(state_path).stop() == []
    assert not state_path.exists()


@needs_proc
def test_stop_refuses_a_root_outside_tmp_lux_demo(tmp_path: Path) -> None:
    state_path = tmp_path / "state.json"
    StackState(tmp_path / "precious").save(state_path)
    (tmp_path / "precious").mkdir()
    with pytest.raises(StackError, match="not a /tmp/lux-demo-"):
        StackStopper(state_path).stop()
    assert (tmp_path / "precious").is_dir()


@needs_proc
def test_stop_treats_a_reused_pid_as_exited_and_never_signals_it(
    tmp_path: Path,
) -> None:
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
        report = StackStopper(state_path).stop()
        assert report == [f"hub (pid {stranger.pid}): already exited (pid reused)"]
        assert stranger.poll() is None
        assert not state_path.exists()
    finally:
        stranger.kill()
        stranger.wait()
        shutil.rmtree(root, ignore_errors=True)


# Injects a failing child (a fake luxd-hub that exits) on purpose; marked integration
# only because it starts a real Xvfb first.
@pytest.mark.integration
@needs_proc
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
def test_start_also_records_the_state_inside_the_stack_root(
    stack: tuple[StackState, Path, tuple[int | None, bool, int | None]],
) -> None:
    state, _, _ = stack
    own = StackState.load(state.own_state_path)
    assert own.root == state.root
    assert set(own.processes) == {"xvfb", "hub", "display"}


@pytest.mark.integration
def test_demo_room_shows_and_inspects_an_interactive_scene(
    stack: tuple[StackState, Path, tuple[int | None, bool, int | None]],
    tmp_path: Path,
) -> None:
    state, _, _ = stack
    driver = StackDriver(state)
    elements = tmp_path / "dialog.json"
    elements.write_text(json.dumps(DIALOG))
    driver.show("proof", elements)
    assert json.loads(driver.inspect("proof", geometry=False))["scene_id"] == "proof"
    x, y = driver.element_center("proof", "cancel")
    assert x > 0 and y > 0
    assert [s["local_id"] for s in json.loads(driver.scenes())["scenes"]] == ["proof"]
    driver.click_element("proof", "cancel")
    assert json.loads(driver.scenes())["scenes"] == []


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

    assert json.loads(driver.events(0))["events"] == []
    assert (
        json.loads(driver.events(200))["events"]
        == json.loads(driver.events(1))["events"]
    )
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
@pytest.mark.parametrize("name", ["display", "hub"])
def test_restart_replaces_one_process_and_keeps_the_others(
    stack: tuple[StackState, Path, tuple[int | None, bool, int | None]],
    name: Literal["display", "hub"],
) -> None:
    before, state_path, _ = stack
    after = StackLauncher(state_path).restart(name)
    assert before.processes[name].is_gone()
    assert after.processes[name].pid != before.processes[name].pid
    kept: Literal["display", "hub"] = "hub" if name == "display" else "display"
    others: tuple[Literal["xvfb", "display", "hub"], ...] = ("xvfb", kept)
    assert all(after.processes[n].pid == before.processes[n].pid for n in others)
    StackDriver(after).ping()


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


@needs_proc
def test_a_second_start_while_the_lock_is_held_fails_clearly(tmp_path: Path) -> None:
    state_path = tmp_path / "state.json"
    with StackLock(state_path), pytest.raises(StackError, match="another demo-stack"):
        StackLauncher(state_path).start()


def test_a_second_stop_while_the_lock_is_held_fails_clearly(tmp_path: Path) -> None:
    state_path = tmp_path / "state.json"
    with StackLock(state_path), pytest.raises(StackError, match="another demo-stack"):
        StackStopper(state_path).stop()


def test_start_refuses_a_platform_without_proc(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    with pytest.raises(StackError, match="needs Linux"):
        StackLauncher(tmp_path / "state.json").start()


def test_save_leaves_no_temp_file_behind(tmp_path: Path) -> None:
    state_path = tmp_path / "state.json"
    StackState(tmp_path / "root").save(state_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["state.json"]


def _driver(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bin_dir: Path | None = None
) -> StackDriver:
    """Return a driver whose stack-up check is off, to test one error path."""

    def no_check(_self: StackDriver, _argv: list[str]) -> None:
        return None

    monkeypatch.setattr(StackDriver, "_require_stack_up", no_check)
    return StackDriver(StackState(tmp_path, ":5", 1), bin_dir)


@pytest.mark.parametrize(
    ("tree", "message"),
    [
        ("not json", "is not JSON"),
        ("[1]", "is not an object"),
        ("{}", "no painted geometry"),
        ('{"geometry": {"kind": "present", "elements": {"a": {}}}}', "painted ids: a"),
        (
            '{"geometry": {"kind": "present", "elements": {"b": {"rect": {}}}}}',
            "malformed rect",
        ),
    ],
)
def test_element_center_reports_what_is_wrong(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, tree: str, message: str
) -> None:
    def fake_inspect(_self: StackDriver, _scene_id: str, *, geometry: bool) -> str:
        assert geometry
        return tree

    monkeypatch.setattr(StackDriver, "inspect", fake_inspect)
    element = "b" if "malformed" in message else "missing"
    with pytest.raises(StackError, match=message):
        _driver(tmp_path, monkeypatch).element_center("scene", element)


@pytest.mark.parametrize(
    "listing",
    ["{}", '{"frames": [], "scenes": [{}]}', '{"frames": [], "scenes": [null]}'],
)
def test_malformed_listing_is_a_stack_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, listing: str
) -> None:
    def answer(_self: StackDriver, *_args: str) -> str:
        return listing

    monkeypatch.setattr(StackDriver, "_lux", answer)
    with pytest.raises(StackError, match="scene list"):
        _driver(tmp_path, monkeypatch).scenes()


def test_missing_show_command_gives_install_hint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source.json"
    source.write_text("{}")
    with pytest.raises(StackError, match="not found; install"):
        _driver(tmp_path, monkeypatch, tmp_path).show("proof", source)


def test_show_only_retries_inspection_for_a_missing_scene(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source.json"
    source.write_text("{}")
    lux = tmp_path / "lux"
    calls = tmp_path / "calls"
    lux.write_text(f"""#!{sys.executable}
import sys, pathlib
calls = pathlib.Path({str(calls)!r})
with calls.open('a') as log:
    print(sys.argv[2], file=log)
if sys.argv[2] == 'show':
    print('shown')
elif len(calls.read_text().splitlines()) == 2:
    sys.exit('{{"code":"not_found","reason":"pending"}}')
else:
    sys.exit('{{"code":"rejected","reason":"not_found"}}')
""")
    lux.chmod(0o755)
    monkeypatch.setattr("tools.demo_stack.driver.PAINT_WAIT", 1)
    with pytest.raises(StackError, match="rejected"):
        _driver(tmp_path, monkeypatch, tmp_path).show("proof", source)
    assert calls.read_text().splitlines() == ["show", "inspect", "inspect"]


def test_a_missing_binary_names_the_package_to_install(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(StackError, match="install ImageMagick"):
        _driver(tmp_path, monkeypatch).screenshot(tmp_path / "shot")


def test_a_command_that_hangs_times_out_with_a_hint(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    lux = bin_dir / "lux"
    lux.write_text(f"#!{sys.executable}\nimport time\ntime.sleep(30)\n")
    lux.chmod(0o755)
    monkeypatch.setattr("tools.demo_stack.driver.COMMAND_TIMEOUT", 0.3)
    with pytest.raises(StackError, match="timed out"):
        _driver(tmp_path, monkeypatch, bin_dir).scenes()


def _full_state(root: Path, pid: int) -> StackState:
    """Return a state naming all three children as the given dead pid."""
    dead = StackProcess(pid, 1, "/nowhere")
    state = StackState(root, ":5", 4321)
    for name in PROCESS_ORDER:
        state = state.with_process(name, dead)
    return state


def test_a_command_against_a_dead_stack_says_the_stack_is_gone(
    tmp_path: Path,
) -> None:
    driver = StackDriver(_full_state(tmp_path, 2**22 + 1))
    with pytest.raises(StackError, match=r"stack is gone .*scene ls"):
        driver.scenes()


def test_a_state_missing_the_display_is_refused(tmp_path: Path) -> None:
    dead = StackProcess(2**22 + 1, 1, "/nowhere")
    state = StackState(tmp_path, ":5", 4321)
    state = state.with_process("xvfb", dead).with_process("hub", dead)
    with pytest.raises(StackError, match=r"did not finish starting \(missing: display"):
        StackDriver(state).scenes()


def test_an_empty_state_is_refused(tmp_path: Path) -> None:
    with pytest.raises(StackError, match="did not finish starting"):
        StackDriver(StackState(tmp_path)).events(1)


def test_a_failed_press_still_releases_the_button(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[str] = []

    def fake_run(_self: StackDriver, argv: list[str]) -> str:
        calls.append(argv[1])
        if argv[1] == "mousedown":
            msg = "xdotool mousedown failed"
            raise StackError(msg)
        return ""

    def fake_window(_self: StackDriver) -> tuple[str, str]:
        return "1", "Lux"

    monkeypatch.setattr(StackDriver, "window", fake_window)
    monkeypatch.setattr(StackDriver, "_run", fake_run)
    monkeypatch.setattr("tools.demo_stack.driver.CLICK_SETTLE", 0)
    with pytest.raises(StackError, match="mousedown failed"):
        _driver(tmp_path, monkeypatch).click(1, 2)
    assert calls[-1] == "mouseup"


@pytest.mark.integration
def test_screenshot_is_a_png_whatever_the_suffix(
    stack: tuple[StackState, Path, tuple[int | None, bool, int | None]],
    tmp_path: Path,
) -> None:
    state, _, _ = stack
    out = StackDriver(state).screenshot(tmp_path / "shot.dat")
    assert out.read_bytes().startswith(b"\x89PNG")


@pytest.mark.integration
@needs_proc
def test_start_and_stop_write_nothing_into_the_callers_cwd(
    x_tools: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cwd = tmp_path / "caller"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    state_path = tmp_path / "state.json"
    StackLauncher(state_path).start()
    StackStopper(state_path).stop()
    assert list(cwd.iterdir()) == []


def test_a_lock_failure_other_than_contention_is_not_called_contention(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def broken(_handle: object, _operation: int) -> None:
        raise OSError(errno.EIO, "input/output error")

    monkeypatch.setattr(fcntl, "flock", broken)
    with pytest.raises(StackError, match="cannot lock"), StackLock(tmp_path / "s.json"):
        pass


def test_a_save_that_cannot_write_is_a_stack_error_and_leaves_no_temp(
    tmp_path: Path,
) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("not a directory")
    with pytest.raises(StackError, match="cannot write the stack state"):
        StackState(tmp_path / "root").save(blocker / "state.json")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["file"]


def test_a_failed_release_is_noted_on_the_original_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fake_run(_self: StackDriver, argv: list[str]) -> str:
        if argv[1] == "mousemove":
            return ""
        msg = f"xdotool {argv[1]} failed"
        raise StackError(msg)

    def fake_window(_self: StackDriver) -> tuple[str, str]:
        return "1", "Lux"

    monkeypatch.setattr("tools.demo_stack.driver.CLICK_SETTLE", 0)
    driver = _driver(tmp_path, monkeypatch)
    monkeypatch.setattr(StackDriver, "window", fake_window)
    monkeypatch.setattr(StackDriver, "_run", fake_run)
    with pytest.raises(StackError) as caught:
        driver.click(1, 2)
    assert "mousedown failed" in str(caught.value)
    assert any("button 1 may still be held" in n for n in caught.value.__notes__)


def test_forget_that_cannot_unlink_is_a_stack_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state_path = tmp_path / "state.json"
    state_path.write_text("{}")

    def refuse(_self: Path, missing_ok: bool = False) -> None:
        assert missing_ok
        raise PermissionError(errno.EACCES, "denied")

    monkeypatch.setattr(Path, "unlink", refuse)
    with pytest.raises(StackError, match="cannot remove the stack state"):
        StackState.forget(state_path)


@pytest.mark.integration
@needs_proc
def test_a_state_that_cannot_be_removed_is_noted_not_substituted(
    x_tools: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    hub = bin_dir / "luxd-hub"
    hub.write_text(
        f"#!{sys.executable}\nprint('boom: cannot bind')\nraise SystemExit(3)\n"
    )
    hub.chmod(0o755)

    def refuse(_path: Path) -> None:
        msg = "cannot remove the stack state: denied"
        raise StackError(msg)

    monkeypatch.setattr(StackState, "forget", staticmethod(refuse))
    launcher = StackLauncher(tmp_path / "state.json", bin_dir)
    try:
        with pytest.raises(StackError, match="boom: cannot bind") as caught:
            launcher.start()
        assert any("cannot remove the stack state" in n for n in caught.value.__notes__)
    finally:
        shutil.rmtree(launcher.state.root, ignore_errors=True)


FAKE_HUB = """#!{python}
import os, pathlib, time
port = pathlib.Path(os.environ["HOME"]) / ".punt-labs" / "lux"
port.mkdir(parents=True, exist_ok=True)
(port / "hub.port").write_text("12345")
time.sleep(60)
"""
FAKE_DISPLAY = """#!{python}
import socket, sys, time
server = socket.socket(socket.AF_UNIX)
server.bind(sys.argv[2])
server.listen()
time.sleep(60)
"""
# `lux ping` signals its parent, as a Ctrl-C or kill would, then hangs.
FAKE_LUX = """#!{python}
import os, signal, time
os.kill(os.getppid(), signal.SIGTERM)
time.sleep(60)
"""


@pytest.mark.integration
@needs_proc
def test_a_signal_during_the_link_wait_aborts_start_and_leaves_nothing(
    x_tools: None, tmp_path: Path
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (
        ("luxd-hub", FAKE_HUB),
        ("luxd-display", FAKE_DISPLAY),
        ("lux", FAKE_LUX),
    ):
        script = bin_dir / name
        script.write_text(body.format(python=sys.executable))
        script.chmod(0o755)
    launcher = StackLauncher(tmp_path / "state.json", bin_dir)
    watched = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    handlers = [signal.getsignal(sig) for sig in watched]
    mask = signal.pthread_sigmask(signal.SIG_BLOCK, [])
    try:
        with pytest.raises(StackInterruptedError, match="interrupted"):
            launcher.start()
        assert [signal.getsignal(sig) for sig in watched] == handlers
        assert signal.pthread_sigmask(signal.SIG_BLOCK, []) == mask
        assert all(child.poll() is not None for child in launcher.children)
        assert not (tmp_path / "state.json").exists()
    finally:
        shutil.rmtree(launcher.state.root, ignore_errors=True)


def test_save_leaves_a_sibling_file_at_the_old_temp_name_alone(tmp_path: Path) -> None:
    state_path = tmp_path / "state.json"
    sibling = tmp_path / "state.json.tmp"
    sibling.write_text("someone else's file")
    StackState(tmp_path / "root").save(state_path)
    assert sibling.read_text() == "someone else's file"
    assert StackState.load(state_path).root == tmp_path / "root"


def test_save_does_not_write_through_a_symlink_at_the_old_temp_name(
    tmp_path: Path,
) -> None:
    state_path = tmp_path / "state.json"
    target = tmp_path / "precious"
    target.write_text("precious content")
    (tmp_path / "state.json.tmp").symlink_to(target)
    StackState(tmp_path / "root").save(state_path)
    assert target.read_text() == "precious content"
    assert StackState.load(state_path).root == tmp_path / "root"


def test_forget_leaves_an_unrelated_temp_file_in_place(tmp_path: Path) -> None:
    state_path = tmp_path / "state.json"
    state_path.write_text("{}")
    unrelated = tmp_path / "state.json.tmp"
    unrelated.write_text("not ours")
    StackState.forget(state_path)
    assert not state_path.exists()
    assert unrelated.read_text() == "not ours"


@needs_proc
@pytest.mark.parametrize("command", ["start", "stop"])
def test_a_symlinked_lock_path_is_refused_and_its_target_untouched(
    tmp_path: Path, command: str
) -> None:
    state_path = tmp_path / "state.json"
    target = tmp_path / "precious"
    target.write_text("precious content")
    (tmp_path / "state.json.lock").symlink_to(target)
    with pytest.raises(StackError, match="lock"):
        if command == "start":
            StackLauncher(state_path).start()
        else:
            StackStopper(state_path).stop()
    assert target.read_text() == "precious content"


def test_a_failed_save_leaves_no_temp_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def refuse(_self: Path, _target: Path) -> Path:
        raise OSError(errno.ENOSPC, "no space left")

    monkeypatch.setattr(Path, "replace", refuse)
    with pytest.raises(StackError, match="cannot write the stack state"):
        StackState(tmp_path / "root").save(tmp_path / "state.json")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_an_unwritable_lock_directory_is_not_blamed_on_a_symlink(
    tmp_path: Path,
) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        with pytest.raises(StackError) as caught, StackLock(locked / "state.json"):
            pass
    finally:
        locked.chmod(0o700)
    assert "symlink" not in str(caught.value)
    assert "cannot open the lock file" in str(caught.value)


def test_a_directory_at_the_lock_path_is_not_a_regular_file(tmp_path: Path) -> None:
    (tmp_path / "state.json.lock").mkdir()
    with (
        pytest.raises(StackError, match="not a regular file"),
        StackLock(tmp_path / "state.json"),
    ):
        pass


def test_a_fifo_at_the_lock_path_is_not_a_regular_file(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "state.json.lock")
    with (
        pytest.raises(StackError, match="not a regular file"),
        StackLock(tmp_path / "state.json"),
    ):
        pass


def test_a_symlinked_lock_path_says_it_is_a_symlink(tmp_path: Path) -> None:
    (tmp_path / "state.json.lock").symlink_to(tmp_path / "elsewhere")
    with (
        pytest.raises(StackError, match="is a symlink"),
        StackLock(tmp_path / "state.json"),
    ):
        pass


def test_taking_an_existing_lock_file_keeps_its_content(tmp_path: Path) -> None:
    lock_file = tmp_path / "state.json.lock"
    lock_file.write_text("keep me")
    with StackLock(tmp_path / "state.json"):
        pass
    assert lock_file.read_text() == "keep me"


def test_a_lock_directory_that_cannot_be_created_says_so(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")
    with pytest.raises(StackError, match="cannot create the lock directory"):
        StackLock(blocker / "sub" / "state.json").__enter__()


def test_an_interrupt_during_save_propagates_unwrapped_and_leaves_no_temp(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def interrupt(_self: Path, _target: Path) -> Path:
        raise KeyboardInterrupt

    monkeypatch.setattr(Path, "replace", interrupt)
    with pytest.raises(KeyboardInterrupt):
        StackState(tmp_path / "root").save(tmp_path / "state.json")
    assert list(tmp_path.iterdir()) == []


def test_a_failed_save_whose_cleanup_also_fails_names_the_leftover_temp(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def refuse_replace(_self: Path, _target: Path) -> Path:
        raise OSError(errno.ENOSPC, "no space left")

    def refuse_unlink(_self: Path, missing_ok: bool = False) -> None:
        assert missing_ok
        raise PermissionError(errno.EACCES, "denied")

    monkeypatch.setattr(Path, "replace", refuse_replace)
    monkeypatch.setattr(Path, "unlink", refuse_unlink)
    with pytest.raises(StackError, match="cannot write the stack state") as caught:
        StackState(tmp_path / "root").save(tmp_path / "state.json")
    (leftover,) = tmp_path.glob(".state.json.*.tmp")
    assert any(str(leftover) in note for note in caught.value.__notes__)


def test_key_holds_modifiers_down_around_the_key() -> None:
    command = StackDriver.key_command("ctrl+shift+w")
    assert command[:4] == ["xdotool", "keydown", "ctrl", "shift"]
    assert command[command.index("key") + 1] == "w"
    assert command[-2:] == ["ctrl", "shift"]
    assert command.index("keyup") > command.index("key")


def test_a_bare_key_is_a_plain_press() -> None:
    assert StackDriver.key_command("Escape") == ["xdotool", "key", "Escape"]


def test_scroll_presses_the_wheel_button_once_per_notch() -> None:
    assert StackDriver.scroll_command("down", 3) == [
        "xdotool",
        "click",
        "--repeat",
        "3",
        "5",
    ]


def test_scrolling_up_uses_the_other_wheel_button() -> None:
    assert StackDriver.scroll_command("up", 1)[-1] == "4"
