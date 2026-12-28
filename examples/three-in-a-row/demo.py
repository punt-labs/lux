"""Verify the native game on a private Linux demo stack, never a desktop."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING
from unittest import TestCase

from native_game import play

from punt_lux.client import LuxClient
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.operations import InspectScope, OpError
from tools.demo_stack.driver import StackDriver
from tools.demo_stack.state import StackState

if TYPE_CHECKING:
    from punt_lux.wire.operations import SceneInspection
    from punt_lux.wire.operations.query_geometry import GeometryPresent

log = logging.getLogger(__name__)


async def painted(client: LuxClient, name: str, expected: str) -> SceneInspection:
    """Wait for the expected game state and a painted board."""
    async with asyncio.timeout(15):
        while True:
            await asyncio.sleep(0.25)
            result = await client.scene.inspect(name, InspectScope(want_geometry=True))
            if isinstance(result, OpError):
                raise RuntimeError(result.reason)
            if (
                expected in result.model_dump_json()
                and result.geometry.kind == "present"
                and "board" in result.geometry.elements
            ):
                return result


def game_name(driver: StackDriver) -> str:
    """Wait for a single instance in this otherwise empty stack."""
    deadline = time.monotonic() + 20
    pattern = re.compile(r"crosses-[0-9a-f]{32}")
    while not (matches := {hit.group() for hit in pattern.finditer(driver.scenes())}):
        if time.monotonic() > deadline:
            raise TimeoutError("No game on the demo stack")
        time.sleep(0.2)
    (name,) = matches
    return name


def require_endpoint(state: StackState) -> None:
    """Match the private stack record to both files written by its live Hub."""
    paths = HubPaths(state.home / ".punt-labs/lux")
    if (
        paths.read_port() != state.hub_port
        or paths.pid_file.recorded_pid() != state.processes["hub"].pid
    ):
        raise RuntimeError("Demo Hub endpoint no longer matches the stack")


def require_removed(driver: StackDriver, name: str, timeout: float = 5) -> None:
    """An owner-end request alone does not confirm scene removal."""
    deadline = time.monotonic() + timeout
    while True:
        scenes = json.loads(driver.scenes())["scenes"]
        if not any(scene["local_id"] == name for scene in scenes):
            return
        if time.monotonic() >= deadline:
            raise TimeoutError("Game exited without clearing its scene")
        time.sleep(0.1)


def exercise(driver: StackDriver, output: Path) -> str:
    """Run on a worker thread so XTEST and CLI waits never stall the game."""
    output.mkdir(parents=True, exist_ok=True)
    check = TestCase()
    log.info(driver.ping())
    name = game_name(driver)
    client = LuxClient.for_identity(
        ClientIdentity(kind="app", name=name, friendly="Games", lease_ttl=60)
    )
    theme = asyncio.run(client.display.get_theme())
    if isinstance(theme, OpError):
        raise RuntimeError(theme.reason)

    def capture(stage: str, expected: str) -> GeometryPresent:
        result = asyncio.run(painted(client, name, expected))
        prefix = output / f"{theme.theme}-{stage}"
        prefix.with_suffix(".json").write_text(result.model_dump_json(indent=2))
        driver.screenshot(prefix.with_suffix(".png"))
        geometry = result.geometry
        if geometry.kind != "present" or geometry.frame is None:
            raise RuntimeError("Missing frame geometry")
        log.info("%s: %s", stage, geometry.frame.rect)
        return geometry

    first = capture("opening", "YOUR TURN")
    rects = first.elements
    frame = first.frame
    for control in ("easy", "reset"):
        button = rects[control].rect
        check.assertEqual((button.width, button.height), (104, 32))

    def click(element: str, dx: int, dy: int) -> None:
        rect = rects[element].rect
        log.info(
            driver.click(
                round(rect.x + dx),
                round(rect.y + dy),
                expect_event=True,
                expect_element=element,
            )
        )

    board = rects["board"].rect
    reset_button = rects["reset"].rect
    check.assertEqual(reset_button.x + reset_button.width, board.x + board.width)
    click("easy", 52, 16)
    asyncio.run(painted(client, name, "Level: Easy"))
    for index in range(3):
        click("board", 62 + 124 * index, 116)
        if index < 2:
            asyncio.run(painted(client, name, f"{index + 2}:{index + 1}"))
    victory = capture("victory", "YOU WIN")
    check.assertEqual(victory.frame, frame)
    click("reset", 52, 16)
    reset = capture("reset", "YOUR TURN")
    check.assertEqual(reset.frame, frame)
    check.assertIn(
        "1   :   0", asyncio.run(painted(client, name, "YOUR TURN")).model_dump_json()
    )
    events = driver.events(10)
    (output / f"{theme.theme}-events.json").write_text(events)
    picks = [
        event
        for event in json.loads(events)["events"]
        if event["event_kind"] == "region_selected"
    ]
    check.assertGreaterEqual(len(picks), 3)
    check.assertTrue(all(event.get("value") is None for event in picks))
    result = asyncio.run(client.frame.end(name))
    if isinstance(result, OpError):
        raise RuntimeError(result.reason)
    return name


def require_window(state: StackState) -> None:
    """Check the live X window, not environ, which setproctitle can erase."""
    lock = state.root.parent / f".X{state.display.removeprefix(':')}-lock"
    if lock.exists() and int(lock.read_text()) != state.processes["xvfb"].pid:
        raise RuntimeError("The X screen belongs to another server")
    # StackDriver searches this screen by the recorded Display PID and requires
    # one visible window. It also rechecks process identity on every command.
    _, title = StackDriver(state).window()
    if title != "Lux":
        raise RuntimeError("Expected the private Lux window")


async def main() -> None:
    """Refuse missing, stale or non-Xvfb demo stacks before generating input."""
    state = StackState.load(Path(".tmp/demo-stack.json"))
    if (
        not state.is_demo_root()
        or not re.fullmatch(r":\d+", state.display)
        or state.hub_port in (0, 8430)
    ):
        raise RuntimeError("Expected a private demo stack")
    for name in ("hub", "display", "xvfb"):
        if not state.processes[name].is_running():
            raise RuntimeError(f"Demo stack {name} is not running")
    xvfb = state.processes["xvfb"].pid
    if Path(f"/proc/{xvfb}/exe").resolve().name != "Xvfb":
        raise RuntimeError("Expected Xvfb")
    require_window(state)
    require_endpoint(state)
    # Pin REST and listener reconnects to the verified port, even if the
    # stack's own discovery file is replaced during the game.
    with TemporaryDirectory(dir=state.root) as home:
        env = state.env()
        env["HOME"] = home
        os.environ.clear()
        os.environ.update(env)
        paths = HubPaths()
        paths.prepare()
        paths.port_path.write_text(str(state.hub_port))
        await run_game(state)


async def run_game(state: StackState) -> None:
    """Drive the game through the private stack and confirm cleanup."""
    driver = StackDriver(state)
    if "crosses-" in driver.scenes():
        raise RuntimeError("Start with a clean demo stack")
    async with asyncio.TaskGroup() as tasks:
        game = tasks.create_task(play())
        name = await asyncio.to_thread(exercise, driver, Path(".tmp/board-demo"))
        await asyncio.wait_for(game, 10)
    require_endpoint(state)
    await asyncio.to_thread(require_removed, driver, name)
    log.info("PASS: X wins, private picks, stable score and frame, scene removed")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
