"""Draw a gridded picture five times smaller in a real window and read it back.

Run as a script under Xvfb; prints one JSON line: the brightness each one-pixel
grid line has on screen.  Real ImGui backend and real GL sampler, so a filter
the backend overrides shows up in the answer.
"""

from __future__ import annotations

import json
import sys
from typing import ClassVar, Self

import imgui_bundle
from imgui_bundle import ImVec2, imgui, immapp
from PIL import Image, ImageDraw

from punt_lux.display.gl_texture import GLTexture, Texture
from punt_lux.display.images.own_filter import OwnFilter


class ShrinkProbe:
    """Paint one gridded texture at a fifth of its size, then exit."""

    _SIDE: ClassVar[int] = 1000
    _SHOWN: ClassVar[int] = 200
    _LINES: ClassVar[tuple[int, ...]] = tuple(range(100, 1000, 100))
    _FRAMES: ClassVar[int] = 5

    _textures: list[Texture]
    _frames: int

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._textures = []
        self._frames = 0
        return self

    def run(self) -> list[int]:
        """Return each grid line's brightest screen value along the middle row."""
        hello_imgui = imgui_bundle.hello_imgui
        params = hello_imgui.RunnerParams()
        params.app_window_params.window_geometry.size = (400, 400)
        params.callbacks.show_gui = self._on_frame
        immapp.run(params)
        shot = hello_imgui.final_app_window_screenshot()
        scale = hello_imgui.final_app_window_screenshot_framebuffer_scale()
        row = shot[int(self._SHOWN / 2 * scale)]
        fifth = self._SHOWN / self._SIDE * scale
        return [
            int(row[int(x * fifth) - 1 : int(x * fifth) + 2, 0].max())
            for x in self._LINES
        ]

    def _on_frame(self) -> None:
        if not self._textures:
            self._textures.append(GLTexture.upload(self._picture()))
        corner = imgui.get_main_viewport().pos
        draw = imgui.get_foreground_draw_list()
        with OwnFilter(draw):
            draw.add_image(
                imgui.ImTextureRef(self._textures[0].id),
                corner,
                ImVec2(corner.x + self._SHOWN, corner.y + self._SHOWN),
            )
        self._frames += 1
        if self._frames == self._FRAMES:
            imgui_bundle.hello_imgui.get_runner_params().app_shall_exit = True

    def _picture(self) -> Image.Image:
        picture = Image.new("RGBA", (self._SIDE, self._SIDE), (0, 0, 0, 255))
        draw = ImageDraw.Draw(picture)
        for x in self._LINES:
            draw.line((x, 0, x, self._SIDE), fill=(255, 255, 255, 255))
        return picture


if __name__ == "__main__":
    sys.stdout.write(json.dumps(ShrinkProbe().run()) + "\n")
