"""FrameBody -- paints the scenes inside one frame as a page, tabs or a stack."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.menus.hidden_id import MenuHiddenId
from punt_lux.display.terminal.remote_sessions import RemoteSessions

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.replica import Frame, SceneReplica

__all__ = ["FrameBody"]


@final
class FrameBody:
    """Lay a frame's scenes out by its layout hint: one page, tabs, or a stack.

    The scene itself is painted by the callback; this object owns only the
    arrangement and the tab close gesture.
    """

    _scenes: SceneReplica
    _paint_scene: Callable[[Frame, str], None]
    __slots__ = ("_paint_scene", "_scenes")

    def __new__(
        cls,
        scenes: SceneReplica,
        paint_scene: Callable[[Frame, str], None],
    ) -> Self:
        """Build a body that paints each scene through ``paint_scene``."""
        self = super().__new__(cls)
        self._scenes = scenes
        self._paint_scene = paint_scene
        return self

    def render(self, frame: Frame, imgui: Any) -> None:
        """Paint the scenes of ``frame``.

        A frame holding one scene shows it directly; several show as tabs, one at a
        time (the default), or stacked under collapsing headers (``"stack"``).
        """
        if not frame.scenes:
            return
        if len(frame.scenes) == 1:
            self._paint(frame, frame.scene_order[0], imgui)
        elif frame.hints.layout == "stack":
            self.render_stack(frame, imgui)
        else:
            self.render_tabs(frame, imgui)

    def render_tabs(self, frame: Frame, imgui: Any) -> None:
        """Paint a multi-scene frame as tabs."""
        if not imgui.begin_tab_bar(f"##frame_tabs_{frame.frame_id}"):
            return
        closed_tabs: list[str] = []
        for scene_id in list(frame.scene_order):
            label = self._scene_label(frame, scene_id)
            closable = True
            selected, tab_open = imgui.begin_tab_item(label, closable)
            if selected:
                frame.active_tab = scene_id
                self._paint(frame, scene_id, imgui)
                imgui.end_tab_item()
            if tab_open is not None and not tab_open:
                closed_tabs.append(scene_id)
        imgui.end_tab_bar()
        for sid in closed_tabs:
            self._scenes.departure.of_dismissal(frame, sid)

    def render_stack(self, frame: Frame, imgui: Any) -> None:
        """Paint a multi-scene frame as vertically stacked collapsing headers.

        A stack has no per-scene close affordance: its scenes are live data feeds
        managed programmatically, not dismissed by the user.
        """
        for scene_id in list(frame.scene_order):
            expanded = self.stack_header(frame, scene_id, imgui)
            # A clipped header can also return False. Only a gesture changes state.
            if imgui.is_item_toggled_open():
                frame.sections.set_open(scene_id, expanded=expanded)
            if expanded:
                imgui.push_id(scene_id)
                try:
                    self._paint(frame, scene_id, imgui)
                finally:
                    imgui.pop_id()

    @classmethod
    def stack_header(cls, frame: Frame, scene_id: str, imgui: Any) -> bool:
        """Paint the same fold in the live and disposable screenshot contexts."""
        imgui.set_next_item_open(frame.sections.is_open(scene_id))
        return bool(imgui.collapsing_header(cls._scene_label(frame, scene_id)))

    def _paint(self, frame: Frame, scene_id: str, imgui: Any) -> None:
        """Paint the scene, or say that its Hub is gone and it reads nothing."""
        if not self._scenes.departure.lost.holds(frame.hub, scene_id):
            self._paint_scene(frame, scene_id)
            return
        RemoteSessions.lost_keys().unavailable()
        imgui.text_wrapped(f"{frame.hub.hostname} went quiet.")
        imgui.text_wrapped("Saving your spot, not your keystrokes.")

    @staticmethod
    def _scene_label(frame: Frame, scene_id: str) -> str:
        """Combine a scene's visible title and its ImGui ID.

        Only the scene id is hashed, so a renamed scene keeps its tab or its
        section's fold.
        """
        title = frame.scenes[scene_id].title or scene_id
        return MenuHiddenId.compose_renamable(title, scene_id)
