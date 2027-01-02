"""A headless ImGui display for popup-lifecycle tests: real ImGui, real RenderLoop.

Nothing here stubs ImGui or its popup stack. Elements reach the production
``RenderLoop`` the way the Hub's pushes do (``_wrap_abc_elements`` then
``handle_framed_scene`` under a real ``HubId``); frames are stepped explicitly
between ``imgui.new_frame()`` and ``imgui.render()``; the mouse and keyboard
are ImGui's own input queue. Observation is limited to what the Display
queues for the Hub: a ``ModalClosed`` fired on a modal, a ``close`` on a
dialog's model. Delivery to the Hub is asserted in
``tests/test_interaction_delivery.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self, cast, final

from imgui_bundle import imgui

from punt_lux.display import RenderLoop
from punt_lux.display.connection.arrivals import ClientDeparted
from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.keys.typing_target import TypingReach, TypingTarget
from punt_lux.display.live_context import LiveContext
from punt_lux.display.settings import INTERFACE_SIZE
from punt_lux.display.setup import DisplaySetup
from punt_lux.wire.model import Element, SceneMessage, TextElement
from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.container_interaction import ModalClosed
from punt_lux.wire.model.dialog_interaction import DialogClosed
from punt_lux.wire.model.elements.dialog import DialogElement
from punt_lux.wire.model.elements.input_text import InputTextElement
from punt_lux.wire.model.elements.modal import ModalElement
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    import pytest

    from punt_lux.display.menus.frame_info_popup import FrameInfoPopup
    from punt_lux.display.replica import Frame
    from punt_lux.display.tiled_frames import TiledFrames
    from punt_lux.wire.model import RemoteEventHandlerInvocation
    from punt_lux.wire.model.element_abc import Element as AbcElement
    from punt_lux.wire.model.frame_ending import EndAction

__all__ = ["OTHER_HUB", "RealImguiPopups"]

# A real Hub id, as production passes: the Display keys a scene's state by
# (hub, scene), so a stub Hub id would hide a lookup that forgets the Hub.
_HUB = HubId("hub.example.com", 4242)
OTHER_HUB = HubId("other.example.com", 4343)
_DISPLAY = (1000.0, 800.0)


@final
class RealImguiPopups:
    """One display, its ImGui context, and a record of every close sent."""

    _server: RenderLoop
    _closes: list[str]
    _generations: list[int]
    _titles: dict[str, str]
    _on_desktop: bool  # is a main window painted behind the frames?
    __slots__ = ("_closes", "_generations", "_on_desktop", "_server", "_titles")

    def __new__(cls, monkeypatch: pytest.MonkeyPatch) -> Self:
        self = super().__new__(cls)
        imgui.create_context()
        io = imgui.get_io()
        io.set_ini_filename(None)
        io.display_size = imgui.ImVec2(*_DISPLAY)
        DisplaySetup.configure_imgui()
        # On macOS ImGui swaps Cmd and Ctrl; the tests inject Ctrl chords.
        io.config_mac_osx_behaviors = False
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
        self._server = RenderLoop("/tmp/test-lux-popups-real.sock")
        self._closes = []
        self._generations = []
        self._titles = {}
        self._on_desktop = False
        self._record_closes(monkeypatch)
        return self

    def _record_closes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Record each close fired toward the Hub, then let it proceed."""
        closes, generations = self._closes, self._generations
        modal_fire, dialog_fire = ModalElement.fire, DialogElement.fire

        def record_modal(elem: ModalElement, event: object) -> None:
            if isinstance(event, ModalClosed):
                closes.append(elem.id)
                generations.append(event.generation)
            modal_fire(elem, event)

        def record_dialog(elem: DialogElement, event: object) -> None:
            if isinstance(event, DialogClosed):
                closes.append(elem.id)
                generations.append(event.generation)
            dialog_fire(elem, event)

        monkeypatch.setattr(ModalElement, "fire", record_modal)
        monkeypatch.setattr(DialogElement, "fire", record_dialog)

    @property
    def layout(self) -> TiledFrames:
        """The production tiling the display paints by."""
        return self._server._tiles

    @property
    def info_popup(self) -> FrameInfoPopup:
        """The frame-info popup the render loop owns."""
        return self._server._frame_info_button.popup

    def show_input(self, frame: str) -> None:
        """Push a scene with a text input into ``frame``: it reads typed keys."""
        field = InputTextElement(id=f"{frame}-input", label="name")
        self._push(frame, field)

    def show_checkbox(self, frame: str) -> None:
        """Push a scene with one checkbox, id ``<frame>-box``, into ``frame``."""
        self.show_wire(
            frame, {"kind": "checkbox", "id": f"{frame}-box", "label": "notify"}
        )

    def click_in(self, frame: str, *, dx: float, dy: float) -> None:
        """Press and release the left button at an offset from ``frame``'s corner."""
        window = self.frame_window(frame)
        io = imgui.get_io()
        io.add_mouse_pos_event(window.pos.x + dx, window.pos.y + dy)
        self.frames(2)
        io.add_mouse_button_event(0, True)
        self.frames(2)
        io.add_mouse_button_event(0, False)
        self.frames(3)

    @staticmethod
    def key(frame: str) -> HubScopedKey:
        """Return the layout's key for ``frame`` on the display's Hub."""
        return HubScopedKey(_HUB, frame)

    def frame_window(self, frame: str) -> imgui.internal.Window:
        """Return ``frame``'s ImGui window, matched by its ``##`` identity."""
        named = [w for w in LiveContext().windows if w.name.endswith(f"\x1f{frame}")]
        return named[0]

    def windows_back_to_front(self) -> list[imgui.internal.Window]:
        """Return every ImGui window in the order it is painted."""
        return list(LiveContext().windows)

    def focused_window_name(self) -> str:
        """Return the name of the window that holds ImGui's keyboard focus."""
        window = cast("imgui.internal.Window | None", LiveContext()._context.nav_window)
        return window.name if window is not None else ""

    def untile(self) -> None:
        """Float the frames, so their geometry is their content's, not a tile's."""
        self._server._tiles.toggle_tiling()

    def on_desktop(self) -> None:
        """Paint a main window behind the frames, as the app does, from here on.

        Only then does a click beside every frame count as one on the desktop.
        """
        self._on_desktop = True

    def destroy(self) -> None:
        """Tear the ImGui context down, and forget which frame typing reached."""
        TypingTarget.shared().begun(TypingReach(), self.key(""))
        imgui.destroy_context()

    # -- the Hub's side ------------------------------------------------------

    def show_modal(
        self,
        element_id: str,
        *,
        frame: str,
        title: str = "",
        inside: Mapping[str, object] | None = None,
        hub: HubId = _HUB,
        generation: int = 0,
        hidden: bool = False,
    ) -> None:
        """Push a one-modal scene into ``frame``; ``inside`` nests a modal in it."""
        title = title or element_id
        self._titles[element_id] = title
        body: list[object] = [{"kind": "text", "id": f"{element_id}-t", "content": "x"}]
        if inside is not None:
            body.append(inside)
        modal = ModalElement.from_dict(
            {
                "kind": "modal",
                "id": element_id,
                "title": title,
                "children": body,
                "open": not hidden,
                "generation": generation,
            }
        )
        self._push(frame, modal, hub=hub)

    @staticmethod
    def modal_spec(element_id: str, title: str = "") -> dict[str, object]:
        """Return the wire dict of a modal, for nesting inside another."""
        return {
            "kind": "modal",
            "id": element_id,
            "title": title or element_id,
            "children": [{"kind": "text", "id": f"{element_id}-t", "content": "x"}],
        }

    def show_dialog(
        self,
        element_id: str,
        *,
        frame: str,
        title: str = "",
        hub: HubId = _HUB,
        generation: int = 0,
        hidden: bool = False,
    ) -> None:
        """Push a one-dialog scene into ``frame``; ``hidden`` pushes it closed."""
        title = title or element_id
        self._titles[element_id] = title
        dialog = DialogElement.from_dict(
            {
                "kind": "dialog",
                "id": element_id,
                "title": title,
                "generation": generation,
            }
        )
        if hidden:
            dialog.model.close()
        self._push(frame, dialog, hub=hub)

    def show_wire(
        self,
        frame: str,
        *specs: Mapping[str, object],
        size: tuple[int, int] | None = None,
        flags: dict[str, bool] | None = None,
        end_action: EndAction = "hub_remove",
        title: str | None = None,
        hub: HubId = _HUB,
        worth_a_look: bool = False,
    ) -> None:
        """Push a scene decoded from wire dicts into ``frame``, as the Hub does.

        ``size`` is the frame's initial window size; without it the Display's
        default applies, which headless is its 400x300 floor. ``flags`` are the
        frame's window flags (``{"auto_resize": True}``).
        """
        factory = agent_element_factory()
        elements: list[Element] = [factory.element_from_dict(spec) for spec in specs]
        self._push(
            frame,
            *elements,
            size=size,
            flags=flags,
            end_action=end_action,
            title=title,
            hub=hub,
            worth_a_look=worth_a_look,
        )

    def render_bare(self, element: AbcElement) -> None:
        """Render ``element`` for one frame in a bare window, outside the scene path.

        The window is closed in ``finally``, so ImGui itself reports any group or
        table the element left open by raising there.
        """
        element.bind_renderer_factory(self._server._imgui_renderer_factory)
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        imgui.begin("bare")
        try:
            element.render()
        finally:
            imgui.end()
            imgui.render()

    def show_text(self, frame: str) -> None:
        """Push a plain text scene into ``frame``: it fixes the frame's render order."""
        self._push(frame, TextElement(id=f"{frame}-text", content="x"))

    def show_text_and_modal(self, element_id: str, *, frame: str) -> None:
        """Push a scene holding a text and a modal, as ``scene_update`` would."""
        modal = ModalElement.from_dict(self.modal_spec(element_id))
        self._titles[element_id] = element_id
        self._push(frame, TextElement(id=f"{frame}-text", content="x"), modal)

    def _push(
        self,
        frame: str,
        *elements: Element,
        hub: HubId = _HUB,
        size: tuple[int, int] | None = None,
        flags: dict[str, bool] | None = None,
        end_action: EndAction = "hub_remove",
        title: str | None = None,
        worth_a_look: bool = False,
    ) -> None:
        msg = SceneMessage(
            id=f"scene-{frame}",
            elements=list(elements),
            frame_id=frame,
            frame_size=size,
            frame_flags=flags,
            frame_end_action=end_action,
            frame_title=title,
            frame_owner_facts=(("Client", "lux"),),
            worth_a_look=worth_a_look,
        )
        self._server._wrap_abc_elements(msg)
        self._server._scenes.handle_framed_scene(msg, owner_fd=1, hub=hub)

    def add_scene(self, frame: str, name: str) -> None:
        """Push a second, stack-layout scene into ``frame``, as a second agent does."""
        self._push_second(frame, name, [TextElement(id=f"{frame}-{name}", content="x")])

    def drop_scene(self, frame: str, name: str) -> None:
        """Remove the scene ``add_scene`` pushed."""
        self._push_second(frame, name, [])

    def show_tab(self, frame: str, name: str, spec: Mapping[str, object]) -> None:
        """Push a second scene into ``frame`` as a tab beside the first."""
        element = agent_element_factory().element_from_dict(spec)
        self._push_second(frame, name, [element], layout="tab")

    def _push_second(
        self,
        frame: str,
        name: str,
        elements: list[Element],
        layout: Literal["tab", "stack"] = "stack",
    ) -> None:
        msg = SceneMessage(
            id=f"scene-{frame}-{name}",
            elements=elements,
            frame_id=frame,
            frame_layout=layout,
            frame_owner_facts=(("Client", "lux"),),
        )
        self._server._wrap_abc_elements(msg)
        self._server._scenes.handle_framed_scene(msg, owner_fd=1, hub=_HUB)

    def dispose_frame(self, frame: str, hub: HubId = _HUB) -> None:
        """Dispose ``frame`` directly, as a session end does."""
        self._server._scenes.dispose_frame(frame, hub)

    def declare(self, hub: HubId, instance_id: str) -> None:
        """Note the instance ID ``hub`` declared when it connected."""
        self._server._scenes.departure.sweep.instances.note(hub, instance_id)

    def holds(self, key: HubScopedKey) -> bool:
        """Return whether the Display still holds the frame ``key`` names."""
        return self._server._scenes._book.frame(key.local, key.hub) is not None

    def replica_frame(self, key: HubScopedKey) -> Frame:
        """Return the replica's frame ``key`` names, for what a menu does to it."""
        frame = self._server._scenes.frame(key.local, key.hub)
        assert frame is not None
        return frame

    def manifest(self, hub: HubId, frames: Sequence[str], live: set[HubId]) -> None:
        """Apply ``hub``'s manifest naming ``frames``' scenes, ``live`` Hubs up."""
        named = frozenset(f"scene-{frame}" for frame in frames)
        sweep = self._server._scenes.departure.sweep
        sweep.run(hub, named, frozenset(live))

    def depart(self, hub: HubId, live: set[HubId]) -> None:
        """Drop ``hub``'s connection, ``live`` Hubs still up."""
        gone = ClientDeparted(ClientGeneration(9), hub, frozenset(live))
        self._server._intake.apply(gone)

    def remove_scene(self, frame: str, hub: HubId = _HUB) -> None:
        """Remove ``frame``'s scene as the Hub does: an empty push for its id."""
        msg = SceneMessage(
            id=f"scene-{frame}",
            elements=[],
            frame_id=frame,
            frame_owner_facts=(("Client", "lux"),),
        )
        self._server._scenes.handle_framed_scene(msg, owner_fd=1, hub=hub)

    def font_scale(self, scale: float) -> None:
        """Choose an interface size ``scale`` times the default, and draw at it.

        Text here is in ImGui's own 13 px face, so it is that size that grows.
        """
        font = self._server._settings.interface_font
        font._size.choose(INTERFACE_SIZE.default * scale)
        imgui.get_style().font_size_base = 13.0 * scale

    def wear(self, theme: str) -> None:
        """Take on ``theme`` as a choice from the Theme menu does."""
        self._server._settings.apply_theme(theme)

    # -- time and input ------------------------------------------------------

    def frames(self, count: int = 1) -> None:
        """Run ``count`` full render passes."""
        for _ in range(count):
            imgui.get_io().delta_time = 1 / 60
            imgui.new_frame()
            if self._on_desktop:
                self._paint_desktop()
            else:
                self._server._render_scene()
            imgui.render()

    def _paint_desktop(self) -> None:
        work = imgui.get_main_viewport()
        imgui.set_next_window_pos((work.work_pos.x, work.work_pos.y))
        imgui.set_next_window_size((work.work_size.x, work.work_size.y))
        flags = imgui.WindowFlags_
        imgui.begin(
            "##desktop",
            None,
            flags.no_bring_to_front_on_focus.value
            | flags.no_move.value
            | flags.no_decoration.value,
        )
        self._server._render_scene()
        imgui.end()

    def begin_dismiss(self, element_id: str) -> None:
        """Click ``element_id``'s title-bar ✕ and stop on the frame ImGui closes it.

        The popup is gone from ImGui's stack when this returns, but no later
        frame has yet run, so nothing has had a chance to notice.
        """
        window = self._window(element_id)
        io = imgui.get_io()
        io.add_mouse_pos_event(window.pos.x + window.size.x - 14, window.pos.y + 10)
        self.frames(2)
        io.add_mouse_button_event(0, True)
        self.frames(2)
        io.add_mouse_button_event(0, False)
        self.frames(1)

    def click_close_button(self, element_id: str) -> None:
        """Dismiss ``element_id`` with its ✕ and let two more frames pass."""
        self.begin_dismiss(element_id)
        self.frames(2)

    def lose_close(
        self, frame: str, element_id: str, generation: int, hub: HubId = _HUB
    ) -> None:
        """Give up the close of showing ``generation``, as an evicted close does."""
        popups = self._server._scenes._popups
        popups.reopen(f"scene-{frame}", element_id, hub.wire_token, generation)

    def hold_escape(self, frames: int) -> None:
        """Hold Escape down for ``frames`` frames, long enough to auto-repeat."""
        io = imgui.get_io()
        io.add_key_event(imgui.Key.escape, True)
        self.frames(frames)
        io.add_key_event(imgui.Key.escape, False)
        self.frames(2)

    def press_escape(self) -> None:
        """Press and release Escape."""
        io = imgui.get_io()
        io.add_key_event(imgui.Key.escape, True)
        self.frames(1)
        io.add_key_event(imgui.Key.escape, False)
        self.frames(2)

    # -- what the test can see -----------------------------------------------

    def _window(self, element_id: str) -> imgui.internal.Window:
        # ImGui keeps the name a window was created with; ``###id`` is its identity.
        suffix = f"###{element_id}"
        named = [w for w in LiveContext().windows if w.name.endswith(suffix)]
        return next((w for w in named if w.was_active), named[0])

    def painted(self, element_id: str) -> bool:
        """Whether ``element_id``'s popup was drawn in the last frame."""
        suffix = f"###{element_id}"
        return any(
            w.name.endswith(suffix) and w.was_active for w in LiveContext().windows
        )

    def widget_keys(self) -> set[str]:
        """Every widget-state key the replica holds, across scenes."""
        snapshots = self._server._scenes.all_widget_snapshots()
        return {key for snapshot in snapshots.values() for key in snapshot}

    def rendered(self, element_id: str) -> bool:
        """Whether ``element_id``'s popup window is active in the current frame."""
        suffix = f"###{element_id}"
        return any(w.name.endswith(suffix) and w.active for w in LiveContext().windows)

    @property
    def shown_count(self) -> int:
        """How many popups the arbiter believes ImGui holds open."""
        return len(self._server._scenes._popups.shown())

    @property
    def queued(self) -> list[RemoteEventHandlerInvocation]:
        """Every user action the Display has queued for the Hub, in order."""
        return list(self._server._outbox.inputs())

    @property
    def placements(self) -> list[RemoteEventHandlerInvocation]:
        """All placement reports, including those for other Hubs."""
        return [e for e in self._server._outbox._queue if e.action == "room_placement"]

    @property
    def close_generations(self) -> list[int]:
        """The generation each modal close named, in order."""
        return list(self._generations)

    @property
    def closes(self) -> list[str]:
        """Element ids whose close reached the Hub, in order."""
        return list(self._closes)

    @property
    def stack_depth(self) -> int:
        """How many popups ImGui holds open."""
        return LiveContext().open_popup_depth
