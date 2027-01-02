"""A child process for the private Room screenshot test."""

from __future__ import annotations

import json
import os
import sys
import tty
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter_ns

import imgui_bundle
import OpenGL.GL as GL
from imgui_bundle import imgui
from PIL import Image

from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.connection.raw_frame import RawFrame
from punt_lux.display.connection.screenshot_captured import ScreenshotCaptured
from punt_lux.display.framebuffer_capture import FramebufferCapture, ScreenReadError
from punt_lux.display.handoff import Handoff
from punt_lux.display.render_loop import RenderLoop
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.display.terminal.view import TerminalView
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.display.tiling.tile_action import SwitchRoom
from punt_lux.terminal.output import SessionSnapshot
from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.terminal.snapshot_encoding import SnapshotEncoding
from punt_lux.wire.model import QueryRequest, SceneMessage
from punt_lux.wire.model.elements.draw import DrawElement
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.frame_provenance import FrameProvenance
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.stream.frames import Frame, FrameKind

hello = imgui_bundle.hello_imgui


def _private_runner() -> imgui_bundle.hello_imgui.RunnerParams:
    assert Path.home() == Path.cwd() == Path(os.environ["XDG_RUNTIME_DIR"])
    if sys.platform == "darwin":
        assert os.environ["RUNNER_ENVIRONMENT"] == "github-hosted"
    else:
        assert os.environ["DISPLAY"].startswith(":") and os.environ["XAUTHORITY"]
    params = hello.RunnerParams()
    params.ini_disable = True
    params.app_window_params.restore_previous_geometry = False
    params.app_window_params.window_geometry.size = (640, 360)
    params.renderer_backend_type = hello.RendererBackendType.open_gl3
    params.platform_backend_type = hello.PlatformBackendType.glfw
    # Hosted macOS guests may lack multisampled pixel formats. The Room
    # attachment is single-sampled, so use a matching window on both runners.
    params.renderer_backend_options.open_gl_options = hello.OpenGlOptions(
        glsl_version="150",
        major_version=3,
        minor_version=2,
        use_core_profile=True,
        use_forward_compat=True,
        anti_aliasing_samples=0,
    )
    params.fps_idling.enable_idling = False
    return params


def _failed_capture() -> None:
    def failed_paint() -> None:
        raise RuntimeError("private content")

    try:
        FramebufferCapture.offscreen(failed_paint)
    except ScreenReadError as error:
        assert "private content" not in str(error)
    else:
        raise AssertionError("paint failure returned pixels")

    def lost_target() -> None:
        GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, 0)

    try:
        FramebufferCapture.offscreen(lost_target)
    except ScreenReadError:
        return
    raise AssertionError("read from the visible window after losing the attachment")


def _terminal(
    name: str, channel: int, received: bytearray, cleanup: ExitStack
) -> TerminalView:
    primary, secondary = os.openpty()
    cleanup.callback(os.close, primary)
    cleanup.callback(os.close, secondary)
    tty.setraw(secondary)
    rgb = "0;0;255" if channel == 1 else "255;215;0"
    output = f"{name} terminal\r\n\x1b[48;2;{rgb}m{' ' * 30}\x1b[0m\r\n$ ".encode()
    os.write(secondary, output)
    data = os.read(primary, len(output))
    assert data == output
    session = RemoteSessions.get("term")
    snapshot = SessionSnapshot(
        "term", len(data), 80, 24, snapshot_version(), data, SnapshotEncoding.VT
    )
    session.begin({**snapshot.to_dict(), "channel": channel})
    session.receive(Frame(channel, FrameKind.SNAPSHOT, snapshot.data))
    assert session.is_attached
    view = session.view
    view.fixed_size = True

    def deliver(keys: bytes) -> None:
        os.write(primary, keys)
        received.extend(os.read(secondary, len(keys)))

    view.on_input = deliver
    return view


def _rooms(
    loop: RenderLoop, inputs: tuple[bytearray, bytearray], cleanup: ExitStack
) -> tuple[TerminalView, TerminalView]:
    layout = loop._tiles._layout
    layout.set_tiling(on=True)
    region = Rect(0, 0, 640, 360)
    keys: list[HubScopedKey] = []
    views: list[TerminalView] = []
    for n, name in enumerate(("Blue", "Gold"), 1):
        layout.apply(SwitchRoom(n))
        layout.rooms.current.rename(name)
        hub = HubId(name.lower() + ".test", n)
        msg = SceneMessage(
            id="same",
            frame_id="same",
            frame_title=name,
            elements=[TerminalElement(id="shell", session="term")],
        )
        loop._wrap_abc_elements(msg)
        loop.scenes.handle_framed_scene(msg, n, hub)
        keys.append(HubScopedKey(hub, "same"))
        layout.sync(keys, region)
        RemoteSessions.enter_scene(hub)
        views.append(_terminal(name, n, inputs[n - 1], cleanup))
    _overlapping_reports(loop, keys, region)
    _unseen_terminal(loop, keys, region)
    return views[0], views[1]


def _unseen_terminal(loop: RenderLoop, keys: list[HubScopedKey], region: Rect) -> None:
    """A third Hub has no replica yet, but names the same session as Gold."""
    tiles = loop._tiles
    hub = HubId("unseen.test", 5)
    msg = SceneMessage(
        id="same",
        frame_id="same",
        frame_title="Pending",
        frame_room=tiles._layout.rooms.room(1).id,
        frame_flags={"floating": True},
        frame_provenance=FrameProvenance(
            host=hub.hostname, client="shell", passive=False
        ),
        elements=[TerminalElement(id="shell", session="term")],
    )
    loop._wrap_abc_elements(msg)
    loop.scenes.handle_framed_scene(msg, 5, hub)
    key = HubScopedKey(hub, "same")
    keys.append(key)
    tiles._layout.sync(keys, region)
    tiles._floats.remember(key, Rect(24, 140, 224, 130), is_open=True)


def _overlapping_reports(
    loop: RenderLoop, keys: list[HubScopedKey], region: Rect
) -> None:
    """A passive report in Blue is in front despite arriving first."""
    tiles = loop._tiles
    blue = tiles._layout.rooms.room(1)
    floats: list[PlaceKey] = []
    for n, colour in enumerate(("#00FF00", "#FF0000"), 3):
        hub = HubId(f"reports-{n}.test", n)
        report = SceneMessage(
            id="daily",
            frame_id="daily",
            frame_title="Daily",
            frame_room=blue.id,
            frame_flags={"floating": True},
            frame_provenance=FrameProvenance(
                host=hub.hostname, client="cron", passive=True
            ),
            elements=[DrawElement(id="sample", width=140, height=50, bg_color=colour)],
        )
        loop._wrap_abc_elements(report)
        loop.scenes.handle_framed_scene(report, n, hub)
        key = HubScopedKey(hub, "daily")
        keys.append(key)
        tiles._layout.sync(keys, region)
        tiles._floats.remember(key, Rect(260, 140, 300, 130), is_open=True)
        floats.append(PlaceKey.of(key))
    tiles._stack.restore(reversed(floats))


def _check_pixels(before: RawFrame, shot: RawFrame, room: int) -> None:
    """Count aligned pixels: repeated blue also spells red across byte boundaries."""

    def colours(frame: RawFrame) -> dict[object, int]:
        size = (frame.width, frame.height)
        image = Image.frombytes("RGBA", size, frame.pixels)
        counts = image.getcolors(maxcolors=frame.width * frame.height)
        assert counts is not None
        return {colour: n for n, colour in counts}

    screen, captured = colours(before), colours(shot)
    blue, gold = (0, 0, 255, 255), (255, 215, 0, 255)
    assert screen[gold] >= 10 and blue not in screen
    assert captured[blue if room == 1 else gold] >= 10
    assert (gold if room == 1 else blue) not in captured
    assert (255, 0, 255, 255) not in captured
    assert (captured.get((0, 255, 0, 255), 0) >= 10) == (room == 1)
    assert (255, 0, 0, 255) not in captured
    if room == 1:
        # The passive report's title ends well before its source disc. Check
        # the interior of the title bar, excluding both edges and the text.
        scale = shot.width / 640
        mark = Image.frombytes("RGBA", (shot.width, shot.height), shot.pixels).crop(
            (
                round(536 * scale),
                shot.height - round(157 * scale),
                round(556 * scale),
                shot.height - round(143 * scale),
            )
        )
        inks = mark.getcolors()
        assert inks is not None and len(inks) > 1
        # The new terminal has a readable status in its body, below the title.
        body = Image.frombytes("RGBA", (shot.width, shot.height), shot.pixels).crop(
            (
                round(32 * scale),
                shot.height - round(210 * scale),
                round(236 * scale),
                shot.height - round(164 * scale),
            )
        )
        assert sum(body.convert("L").histogram()[151:]) >= 10


def main() -> None:
    """Read two distinct images in one swap and verify focus and input."""
    params = _private_runner()
    typed = bytearray()
    foreign = bytearray()
    resizes: list[tuple[int, int]] = []
    visible_ms: list[float] = []
    capture_ms: list[float] = []
    paint_ms: list[float] = []
    letters = "roomisolation"
    handoff = Handoff.detached()
    loop = RenderLoop(handoff=handoff)
    layout = loop._tiles._layout
    cleanup = ExitStack()
    cleanup.callback(RemoteSessions.close_all)
    hidden, view = _rooms(loop, (foreign, typed), cleanup)

    def resized(cols: int, rows: int) -> None:
        resizes.append((cols, rows))

    hidden.on_resize = resized
    handoff.outbox.drain()
    expected = layout.snapshot()
    expected_order = loop._tiles._stack.order

    def draw() -> None:
        started = perf_counter_ns()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(640, 360))
        if imgui.get_frame_count() == 2:
            imgui.set_next_window_focus()
        imgui.begin("Gold")
        focused = view.render_in_child("visible")
        imgui.end()
        if imgui.get_frame_count() >= 5:
            assert focused
            paint_ms.append((perf_counter_ns() - started) / 1e6)
        imgui.get_foreground_draw_list().add_rect_filled(
            imgui.ImVec2(500, 270), imgui.ImVec2(600, 300), 0xFFFF00FF
        )

    def capture() -> None:
        index = imgui.get_frame_count() - 5
        if index < 0:
            return
        started = perf_counter_ns()
        before = FramebufferCapture.read_frame()
        visible_ms.append((perf_counter_ns() - started) / 1e6)
        ctx = imgui.get_current_context()
        if index == 0:
            _failed_capture()
            assert imgui.get_current_context() is ctx
        room = 2 if index == len(letters) else 1
        started = perf_counter_ns()
        loop._queries.answer(
            QueryRequest(
                id=index + 1,
                method="screenshot",
                params={"room_id": layout.rooms.room(room).id},
            ),
            ClientGeneration(1),
        )
        loop._turn.before_swap()
        capture_ms.append((perf_counter_ns() - started) / 1e6)
        (item,) = handoff.outbox.drain()
        assert isinstance(item, ScreenshotCaptured), item
        shot = item.frame.raw
        assert item.frame.room_number == room
        assert item.frame.room_name == layout.rooms.room(room).name
        assert layout.snapshot() == expected
        assert loop._tiles._stack.order == expected_order
        if index == 0:
            Path("blue.png").write_bytes(shot.screenshot().data)
        _check_pixels(before, shot, room)
        assert (before.width, before.height) == (shot.width, shot.height)
        assert imgui.get_current_context() is ctx
        assert FramebufferCapture.read_frame() == before != shot
        assert typed.decode() == letters[:index] and not foreign and not resizes
        if index == len(letters):
            params.app_shall_exit = True
            Path("gold.png").write_bytes(before.screenshot().data)
            Path("scoped-gold.png").write_bytes(shot.screenshot().data)
            Path("timing.json").write_text(
                json.dumps(
                    {
                        "paint_ms": paint_ms,
                        "visible_read_ms": visible_ms,
                        "capture_ms": capture_ms,
                        "typed": typed.decode(),
                        "foreign": foreign.decode(),
                        "selection": layout.rooms.current.name,
                        "size": [shot.width, shot.height],
                    }
                )
            )
        else:
            imgui.get_io().add_input_character(ord(letters[index]))

    params.callbacks.show_gui = draw
    params.callbacks.before_swap = capture
    with cleanup:
        hello.run(params)
    assert typed.decode() == letters


if __name__ == "__main__":
    main()
