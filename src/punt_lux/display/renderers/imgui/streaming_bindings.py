"""Ordered ImGui adapter bindings for the streaming leaf kinds."""

from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from punt_lux.display.renderers.imgui.log import ImGuiLogRenderer
from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.renderer import Renderer

__all__ = ["ImGuiStreamingBindings"]


class ImGuiStreamingBindings:
    """The adapters for kinds a client grows by appending."""

    _DISPATCH: ClassVar[tuple[tuple[type, Callable[..., Renderer]], ...]] = (
        (LogElement, ImGuiLogRenderer),
    )

    @classmethod
    def table(cls) -> tuple[tuple[type, Callable[..., Renderer]], ...]:
        """Return the (element type, adapter) pairs."""
        return cls._DISPATCH
