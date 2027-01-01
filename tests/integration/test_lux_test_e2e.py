"""Exercise a real pytest subprocess and the Display-to-Hub rerun path."""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

from punt_lux.client.facade import LuxClient
from punt_lux.display import RenderLoop
from punt_lux.display.connection.outbound import Interaction
from punt_lux.display.replica.emit import NoOpEmit
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.tiling.placement import Mode
from punt_lux.display.tiling.tile_action import MoveToRoom, SwitchRoom
from punt_lux.hub import hub, hub_display
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.model import ButtonElement, SceneMessage
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.element_factory import JsonElementFactory
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.identity import HubId, HubScopedKey
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId, Topic
from punt_lux.wire.model.interaction import ButtonClicked
from punt_lux.wire.model.raising_publish_sink import RaisingPublishSink
from punt_lux.wire.model.renderers.raising import RaisingRendererFactory
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations.inspect_scope import HUB_ONLY
from punt_lux.wire.operations.query_inspection import SceneInspection
from punt_lux_test.pytest_harness import PytestHarness
from punt_lux_test.results import BuildState
from punt_lux_test.scene import BuildScene
from tests.client.test_ws_e2e import _running_luxd
from tests.display.inline_connections import feed, identify
from tests.display.test_frame_origin_rooms import _Imgui
from tests.e2e.rig import InProcessLoop, SyncReplicator

if TYPE_CHECKING:
    from punt_lux.wire.model import Element

pytestmark = pytest.mark.integration
_FRAME = "build-results"
_SESSION = "0a1b2c3d.1"


async def _wait_for_summary(client: LuxClient, prefix: str) -> SceneInspection:
    async with asyncio.timeout(15):
        while True:
            result = await client.scene.inspect(_FRAME, HUB_ONLY)
            if isinstance(result, SceneInspection) and str(
                result.elements[0].resolved_props["content"]
            ).startswith(prefix):
                return result
            await asyncio.sleep(0.02)


def _click(button: ButtonElement, scene: str) -> None:
    button.fire(
        ButtonClicked(
            scene_id=SceneId(scene),
            element_id=ElementId(button.id),
            owner_id=ClientId("display"),
        )
    )


def test_failed_test_reruns_through_the_hub_on_the_same_frame(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asyncio.run(_check_rerun(tmp_path, monkeypatch))


async def _check_rerun(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    monkeypatch.setenv("LUX_TERM_SESSION", _SESSION)
    monkeypatch.delenv("TMUX", raising=False)
    scripts = Path(sys.executable).parent
    monkeypatch.setenv("PATH", f"{scripts}{os.pathsep}{os.environ['PATH']}")
    assert shutil.which("pytest")
    (tmp_path / "test_build_fixture.py").write_text(
        """from pathlib import Path
from time import sleep

def record(name):
    with Path('runs').open('a') as log:
        log.write(name + '\\n')

def test_ok():
    record('ok')

def test_repair():
    record('repair')
    while not Path('finish').exists():
        sleep(0.02)
    assert Path('fixed').exists()
"""
    )
    paths = HubPaths()
    paths.prepare()
    with _running_luxd() as port, closing(InProcessLoop.start()) as rig:
        paths.port_path.write_text(str(port))
        client = LuxClient.for_identity(
            ClientIdentity(kind="app", name=_FRAME, friendly="Build Results"),
            origin=rig.terminal(_SESSION),
        )
        applet = await asyncio.create_subprocess_exec(
            str(scripts / "lux-test"),
            "--frame-id",
            _FRAME,
            "--",
            "test_build_fixture.py",
        )
        try:
            await _wait_for_summary(client, "RUNNING  |  1 passed")
            (tmp_path / "finish").touch()
            await _wait_for_summary(client, "FAILED  |  1 passed  |  1 failed")
            scene_id = next(
                s for s in hub_display.live_scene_ids() if s.endswith(_FRAME)
            )
            SyncReplicator(rig).mark_dirty(scene_id)
            button = rig.resolve_replica("rerun-1")
            assert isinstance(button, ButtonElement)
            (tmp_path / "fixed").touch()
            _click(button, scene_id)
            assert len(rig.cross()) == 1
            assert Topic("build.rerun") in hub.topics_for(client.identity.connection_id)
            await _wait_for_summary(client, "PASSED  |  2 passed")
            assert (tmp_path / "runs").read_text().splitlines() == [
                "ok",
                "repair",
                "repair",
            ]
            assert scene_id in hub_display.live_scene_ids()
            assert rig.holds_frame(scene_id)
        finally:
            if applet.returncode is None:
                applet.kill()
            await applet.wait()
            await client.scene.clear(_FRAME)


def test_remote_build_tiles_with_its_terminal_and_offers_click_to_its_hub(
    tmp_path: Path,
) -> None:
    local = HubId("desk.invalid", 1)
    remote = HubId("worker.invalid", 2)
    screen = RenderLoop(str(tmp_path / "unused.sock"))
    identify(screen, 10, hub_id=local)
    identify(screen, 20, hub_id=remote)
    for fd in (10, 20):
        feed(
            screen,
            fd,
            SceneMessage(
                id="terminal",
                elements=[TerminalElement(id="term", session=_SESSION)],
                frame_id="terminal",
            ),
        )

    tiles = screen._tiles
    tiles.begin_pass(screen._scenes.on_screen_frames(), _Imgui(), theme=LuxTheme.dark())
    tiles.raise_frame("terminal", remote)
    tiles.apply(MoveToRoom(2))
    tiles.apply(SwitchRoom(1))

    state = BuildState(PytestHarness(()))
    state.begin(("pytest",), selective=False)
    state.apply("test_build_fixture.py::test_repair FAILED")
    state.finish(1)
    request = BuildScene(_FRAME, "Build Results", state).render(interactive=True)
    factory = JsonElementFactory(
        renderer_factory=RaisingRendererFactory(),
        emit=NoOpEmit(),
        publish_sink=RaisingPublishSink("build-results test"),
    )
    for fd in (10, 20):
        message = SceneMessage(
            id=request.scene_id,
            elements=cast(
                "list[Element]", [factory.decode(raw) for raw in request.elements]
            ),
            frame_id=_FRAME,
            frame_origin=TerminalOrigin.parse(_SESSION),
        )
        screen._wrap_abc_elements(message)
        feed(screen, fd, message)

    tiles.begin_pass(screen._scenes.on_screen_frames(), _Imgui(), theme=LuxTheme.dark())
    remote_key = HubScopedKey(remote, _FRAME)
    assert (
        tiles.room_of(remote_key)
        == tiles.room_of(HubScopedKey(remote, "terminal"))
        == 2
    )
    assert tiles.room_of(HubScopedKey(local, _FRAME)) == 1
    tiles.apply(SwitchRoom(2))
    placement = tiles.begin_pass(
        screen._scenes.on_screen_frames(), _Imgui(), theme=LuxTheme.dark()
    )
    remote_frame = screen._scenes.frame(_FRAME, remote)
    assert remote_frame is not None
    assert placement.placements[remote_key].mode is Mode.TILED
    screen._outbox.painting(remote_key)
    shown = remote_frame.scenes[_FRAME]
    row = shown.elements[-1]
    button = next(e for e in row.child_elements() if isinstance(e, ButtonElement))
    _click(button, _FRAME)
    screen._outbox.flush()
    offered = [
        item
        for item in screen._intake.handoff.outbox.drain()
        if isinstance(item, Interaction)
    ]
    reports = [item for item in offered if item.event.action == "room_placement"]
    inputs = [item for item in offered if item.event.action != "room_placement"]
    assert [(item.hub_token, item.event.element_id) for item in inputs] == [
        (remote.wire_token, "rerun-0")
    ]
    events = screen._intake.handoff.log.report("events")["events"]
    assert [event["element_id"] for event in events] == ["rerun-0"]

    # Both Hubs use identical frame names. Only the worker terminal moves,
    # and each build must report the Room of its own terminal.
    desk = tiles._layout.assigned(HubScopedKey(local, "terminal"))
    worker = tiles._layout.assigned(HubScopedKey(remote, "terminal"))
    assert desk and worker and desk != worker
    assert [
        (item.hub_token, item.event.element_id, item.event.value["room"])
        for item in reports
    ] == [
        (local.wire_token, "terminal", desk),
        (remote.wire_token, "terminal", desk),
        (remote.wire_token, "terminal", worker),
        (local.wire_token, _FRAME, desk),
        (remote.wire_token, _FRAME, worker),
    ]
