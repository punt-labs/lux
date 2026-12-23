"""Compose replicated menus for the application bar and World panel.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.menus import MenuModel
from punt_lux.display.menus.own_menus import OwnMenus as OwnMenus  # reexport
from punt_lux.display.replica.hub_menu_decoder import HubMenuDecoder
from punt_lux.display.replica.menu_surfaces import MenuSurfaces
from punt_lux.display.replica.projects_bar import ProjectsBar
from punt_lux.display.replica.replicated_menus import ReplicatedMenus
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from punt_lux.display.keys.hub_item_chords import HubItemChords
    from punt_lux.display.menus.model import Submenu
    from punt_lux.display.menus.wire import WireMenu
    from punt_lux.display.replica.frame import Frame
    from punt_lux.display.replica.menu_stats import MenuStats
    from punt_lux.wire.model import RemoteEventHandlerInvocation

__all__ = ["MenuReplica"]

# The two replace_* methods' own-Hub default; production passes a real HubId.
_NO_HUB = HubId.stub()


@final
class MenuReplica:
    """Bind the replicated menu state to both rendering surfaces."""

    _emit_event: Callable[[RemoteEventHandlerInvocation], None]
    _on_raise_frame: Callable[[str, HubId], None]
    _own: OwnMenus
    _menus: ReplicatedMenus
    _projects_bar: ProjectsBar
    _surfaces: MenuSurfaces
    __slots__ = (
        "_emit_event",
        "_menus",
        "_on_raise_frame",
        "_own",
        "_projects_bar",
        "_surfaces",
    )

    def __new__(
        cls,
        *,
        emit_event: Callable[[RemoteEventHandlerInvocation], None],
        on_raise_frame: Callable[[str, HubId], None],
        get_frames: Callable[[], Mapping[str, Frame]],
        own: OwnMenus,
        hub_chords: HubItemChords,
    ) -> Self:
        """Compose a replica around an already-built :class:`OwnMenus`."""
        self = super().__new__(cls)
        self._emit_event = emit_event
        self._on_raise_frame = on_raise_frame
        self._own = own
        self._menus = ReplicatedMenus()
        self._projects_bar = ProjectsBar(emit_event, on_raise_frame)
        self._surfaces = MenuSurfaces(
            menu_model=self.menu_model, get_frames=get_frames, hub_chords=hub_chords
        )
        return self

    @property
    def agent_menus(self) -> tuple[WireMenu, ...]:
        return self._menus.agent_menus

    def replace_agent_menus(
        self, payloads: Sequence[object], hub: HubId = _NO_HUB
    ) -> None:
        """Take one Hub's agent bar; drops malformed menus."""
        self._menus.replace_agent_menus(payloads, hub)

    @property
    def callback_menus(self) -> tuple[WireMenu, ...]:
        return self._menus.callback_menus

    def replace_callback_menus(
        self, payloads: Sequence[object], hub: HubId = _NO_HUB
    ) -> None:
        """Take one Hub's ``Projects`` submenus."""
        self._menus.replace_callback_menus(payloads, hub)

    def inventory_report(self, **_kwargs: object) -> dict[str, Any]:
        """Every menu line held, as the ``list_menus`` query reports it."""
        return self._menus.inventory_report()

    def forget_hub(self, hub: HubId) -> None:
        """Retire a departed Hub's agent and callback menus -- no stale entry."""
        self._menus.forget_hub(hub)

    @property
    def stats(self) -> MenuStats:
        """This replica's live menu counts, for diagnostics."""
        return self._menus.stats

    def menu_model(self) -> MenuModel:
        """Compose the menu model for this frame with handlers scoped to their Hub."""
        decoder = HubMenuDecoder(self._emit_event, self._on_raise_frame)
        return MenuModel(
            [
                self._own.lux_section(),
                *self._projects_bar.sections(self._menus.callback_menus),
                *decoder.agent(self._menus.agent_by_hub()),
                *self._own.chrome_sections(),
            ]
        )

    def hub_sections(self) -> list[Submenu]:
        """Return the menus the Hubs sent, decoded for their clicks."""
        decoder = HubMenuDecoder(self._emit_event, self._on_raise_frame)
        return [
            *self._projects_bar.sections(self._menus.callback_menus),
            *decoder.agent(self._menus.agent_by_hub()),
        ]

    def show_menus(self) -> None:
        """Render the menu bar; the ImGui runner's per-frame callback."""
        self._surfaces.show_menus()

    def render_bar(self, imgui: Any) -> None:
        """Render the menu model as the application menu bar."""
        self._surfaces.render_bar(imgui)

    def render_world_panel(self, imgui: Any) -> None:
        """Render the menu model in the World panel, while open."""
        self._surfaces.render_world_panel(imgui)

    def check_world_menu_background_click(self, imgui: Any) -> None:
        """Toggle the World panel on a background left click."""
        self._surfaces.check_world_menu_background_click(imgui)

    @property
    def world_menu_open(self) -> bool:
        """Return whether the World panel is showing."""
        return self._surfaces.world_menu_open
