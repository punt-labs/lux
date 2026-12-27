"""FittedGroup -- an ImGui group no wider than what its contents need."""

from __future__ import annotations

from typing import Self, final

from imgui_bundle import imgui

__all__ = ["FittedGroup"]


@final
class FittedGroup:
    """Open and close a group without claiming the width a table was stretched to.

    A table that fills its window tells ImGui how wide its columns need it, so a
    window can shrink to that. A group around it reports the whole stretched
    rectangle as content instead, which holds the window at the width it has.
    """

    _reach: float  # how far right the window's content went before the group
    __slots__ = ("_reach",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._reach = 0.0
        return self

    def open(self) -> None:
        """Begin the group."""
        self._reach = imgui.internal.get_current_window().dc.cursor_max_pos.x
        imgui.begin_group()

    def close(self) -> None:
        """End the group, leaving its rectangle as ImGui's last item."""
        cursor = imgui.internal.get_current_window().dc
        reach = max(self._reach, cursor.cursor_max_pos.x)
        imgui.end_group()
        cursor.cursor_max_pos = imgui.ImVec2(reach, cursor.cursor_max_pos.y)
