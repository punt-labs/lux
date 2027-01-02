"""Click a stack header and compare its live and captured pixels in private GL."""

from pathlib import Path

from imgui_bundle import imgui
from PIL import Image

from punt_lux.display.connection.raw_frame import RawFrame
from punt_lux.display.framebuffer_capture import FramebufferCapture
from punt_lux.display.handoff import Handoff
from punt_lux.display.render_loop import RenderLoop
from punt_lux.display.tiling.tile_action import SwitchRoom
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements.draw import DrawElement
from punt_lux.wire.model.geometry import Rect
from tests.display.room_capture_demo import _private_runner, hello


def _expanded(raw: RawFrame, name: str) -> bool:
    Path(f"{name}.png").write_bytes(raw.screenshot().data)
    image = Image.frombytes("RGBA", (raw.width, raw.height), raw.pixels)
    counts = image.getcolors(raw.width * raw.height)
    assert counts is not None
    inks = {ink for n, ink in counts if n > 100}
    assert (0, 255, 0, 255) in inks
    return (255, 0, 0, 255) in inks


def main() -> None:
    """Keep the green section visible while closing and reopening the red one."""
    params = _private_runner()
    loop = RenderLoop(handoff=Handoff.detached())
    layout = loop._tiles._layout
    layout.set_tiling(on=True)
    room = layout.rooms.current
    for name, colour in (("First", "#FF0000"), ("Second", "#00FF00")):
        msg = SceneMessage(
            id=name,
            frame_id="Report",
            frame_layout="stack",
            elements=[DrawElement(id="sample", width=140, height=50, bg_color=colour)],
        )
        loop._wrap_abc_elements(msg)
        loop.scenes.handle_framed_scene(msg, 1)
    (frame,) = loop.scenes.all_frames()
    layout.sync([frame.key], Rect(0, 0, 640, 360))
    arrow = (0.0, 0.0)

    def click() -> None:
        io = imgui.get_io()
        io.add_mouse_pos_event(*arrow)
        tick = imgui.get_frame_count()
        if tick in (4, 5, 10, 11):
            io.add_mouse_button_event(0, tick in (4, 10))

    def draw() -> None:
        nonlocal arrow
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(640, 360))
        imgui.begin("Report")
        cursor = imgui.get_cursor_screen_pos()
        inset = imgui.get_frame_height() / 2
        arrow = (cursor.x + inset, cursor.y + inset)
        loop._body.render(frame, imgui)
        imgui.end()

    def capture() -> None:
        tick = imgui.get_frame_count()
        if tick not in (4, 8, 9, 14):
            return
        visible = FramebufferCapture.read_frame()
        expected = tick in (4, 14)
        assert _expanded(visible, f"live-{tick}") == expected, tick
        shots = []
        for number in (1, 2):
            layout.apply(SwitchRoom(number))
            shot = loop._queries._screenshots._capture(room.id)
            shots.append(_expanded(shot.raw, f"capture-{tick}-{number}"))
            assert layout.rooms.current.number == number
        layout.apply(SwitchRoom(1))
        assert shots == [expected, expected], (tick, shots, expected)
        if tick == 14:
            params.app_shall_exit = True

    params.callbacks.pre_new_frame = click
    params.callbacks.show_gui = draw
    params.callbacks.before_swap = capture
    hello.run(params)


if __name__ == "__main__":
    main()
