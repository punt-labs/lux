"""HubSections: the Hubs' menus as clickable sections, built once per change."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.replica.hub_menu_decoder import HubMenuDecoder
from punt_lux.display.replica.projects_bar import ProjectsBar

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.keys.hub_item_chords import HubItemChords
    from punt_lux.display.menus.model import Submenu
    from punt_lux.display.replica.replicated_menus import ReplicatedMenus
    from punt_lux.wire.model.identity import HubId

__all__ = ["HubSections"]


@final
class HubSections:
    """Decode what the Hubs sent, show each item with the chord the keymap gave it.

    The same sections come back until a Hub replaces its menus, so a painted frame
    rebuilds nothing, and a Hub item's shown shortcut is the one that is bound.
    """

    _projects: ProjectsBar
    _decoder: HubMenuDecoder
    _chords: HubItemChords
    _signature: tuple[object, ...]
    _sections: tuple[Submenu, ...]
    __slots__ = ("_chords", "_decoder", "_projects", "_sections", "_signature")

    def __new__(
        cls,
        emit_event: Callable[..., None],
        on_raise_frame: Callable[[str, HubId], None],
        chords: HubItemChords,
        click_room: Callable[[], str] = str,
    ) -> Self:
        self = super().__new__(cls)
        self._projects = ProjectsBar(emit_event, on_raise_frame, click_room)
        self._decoder = HubMenuDecoder(emit_event, on_raise_frame)
        self._chords = chords
        self._signature = ()
        self._sections = ()
        return self

    def of(self, menus: ReplicatedMenus) -> tuple[Submenu, ...]:
        """Return the Hubs' menus, decoded again only when a Hub replaced its own."""
        signature = (menus.callback_menus, *menus.agent_menus)
        if not self._same_as_last(signature):
            self._signature = signature
            decoded = (
                *self._projects.sections(menus.callback_menus),
                *self._decoder.agent(menus.agent_by_hub()),
            )
            self._sections = tuple(s.rekeyed(self._chords) for s in decoded)
        return self._sections

    def _same_as_last(self, signature: tuple[object, ...]) -> bool:
        last = self._signature
        return len(signature) == len(last) and all(
            a is b for a, b in zip(signature, last, strict=True)
        )
