"""demo_stack -- an isolated Hub and Display on Xvfb that an agent can click in."""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from tools.demo_stack import (
    OPERATOR_PORT,
    StackDriver,
    StackError,
    StackLauncher,
    StackReaper,
    StackState,
)

_MISSING = [t for t in ("Xvfb", "xdotool", "import") if shutil.which(t) is None]
needs_x = pytest.mark.skipif(
    bool(_MISSING), reason=f"demo stack needs {', '.join(_MISSING)} on PATH"
)

DIALOG = {
    "elements": [
        {
            "kind": "dialog",
            "id": "d",
            "title": "Confirm",
            "children": [
                {"kind": "button", "id": "ok", "label": "OK", "click": "confirm"},
                {
                    "kind": "button",
                    "id": "cancel",
                    "label": "Cancel",
                    "click": "cancel",
                },
            ],
        }
    ]
}


def test_load_without_a_stack_names_the_fix(tmp_path: Path) -> None:
    with pytest.raises(StackError, match="make demo-stack"):
        StackState.load(tmp_path / "absent.json")


def test_env_points_every_lux_path_into_the_stack_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("LUX_SOCKET", "/run/user/1000/lux/display.sock")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    state = StackState(tmp_path, ":7", 1234, tmp_path / "run" / "display.sock", {})
    env = state.env()
    assert env["HOME"] == str(tmp_path / "home")
    assert env["LUX_SOCKET"] == str(tmp_path / "run" / "display.sock")
    assert env["XDG_RUNTIME_DIR"] == str(tmp_path / "run")
    assert env["DISPLAY"] == ":7"
    assert "WAYLAND_DISPLAY" not in env


@pytest.fixture
def stack(tmp_path: Path) -> Iterator[tuple[StackState, Path]]:
    state_path = tmp_path / "state.json"
    state = StackLauncher(state_path).start()
    try:
        yield state, state_path
    finally:
        if state_path.exists():
            StackReaper.stop(state_path)


@pytest.mark.integration
@needs_x
def test_cancel_click_reaches_the_isolated_hub(
    stack: tuple[StackState, Path], tmp_path: Path
) -> None:
    state, _ = stack
    operator_socket = Path(f"/run/user/{os.getuid()}/lux/display.sock")
    assert state.hub_port != OPERATOR_PORT
    assert state.socket != operator_socket
    assert state.root not in Path.home().parents
    assert state.home != Path.home()

    elements = tmp_path / "dialog.json"
    elements.write_text(json.dumps(DIALOG))
    driver = StackDriver(state)
    driver.show("demo-dialog", elements)
    x, y = driver.element_center("demo-dialog", "cancel")
    driver.click(x, y)

    events = json.loads(driver.events(10))["events"]
    assert [(e["element_id"], e["event_kind"]) for e in events] == [
        ("cancel", "button_clicked")
    ]
    assert json.loads(driver.scenes())["scenes"] == []


@pytest.mark.integration
@needs_x
def test_screenshot_writes_a_png(
    stack: tuple[StackState, Path], tmp_path: Path
) -> None:
    state, _ = stack
    out = StackDriver(state).screenshot(tmp_path / "shot.png")
    assert out.read_bytes().startswith(b"\x89PNG")


@pytest.mark.integration
@needs_x
def test_stop_leaves_nothing_running(stack: tuple[StackState, Path]) -> None:
    state, state_path = stack
    pids = dict(state.pids)
    StackReaper.stop(state_path)
    assert not state.root.exists()
    assert not state_path.exists()
    for name, pid in pids.items():
        assert StackReaper.is_gone(pid), f"{name} (pid {pid}) still running"
