"""The render loop can be built: everything it wires together is there.

Building it binds the key commands and the menus to a real ``TiledFrames``, so a
method either of them names but the class lacks fails here, without a window.
"""

from __future__ import annotations

from punt_lux.display import RenderLoop


def test_the_render_loop_wires_every_command_to_what_it_runs() -> None:
    assert RenderLoop("/tmp/test-lux-wiring.sock")
