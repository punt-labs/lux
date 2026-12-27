"""ProcessReport -- the answer to ``get_display_info``: who this Display is."""

from __future__ import annotations

import os
import time
from typing import Self, final

import imgui_bundle

from punt_lux.wire.model.elements.abc_kind_table import DEFAULT_ABC_REGISTRY

__all__ = ["ProcessReport"]


@final
class ProcessReport:
    """Reports the Display's backend, window, frame rate, pid and uptime."""

    _start_time: float
    __slots__ = ("_start_time",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._start_time = time.time()
        return self

    def display_info(self, **_kwargs: object) -> dict[str, object]:
        """Return display server metadata."""
        params = imgui_bundle.hello_imgui.get_runner_params()
        size = params.app_window_params.window_geometry.size
        return {
            "backend": str(params.renderer_backend_type),
            "window_width": size[0],
            "window_height": size[1],
            "fps": round(imgui_bundle.hello_imgui.frame_rate(), 1),
            "pid": os.getpid(),
            "uptime_seconds": round(time.time() - self._start_time, 1),
            "protocol_version": "1.0",
            "element_kinds": len(DEFAULT_ABC_REGISTRY.all_kinds),
        }
